"""Headless and GTK4 tests for Stage 5 general parametric rules & constraints."""

from __future__ import annotations

import math
from types import SimpleNamespace
from unittest.mock import MagicMock
import xml.etree.ElementTree as ET

import cairo
import pytest

from EstiSketch import config
from EstiSketch.Canvas.canvas_draw import CanvasDrawMixin
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.Canvas.project_reset import reset_canvas_content
from EstiSketch.components import (
    Beam,
    Circle,
    Column,
    Fixture,
    Layer,
    Level,
    ParametricConstraint,
    Railing,
    Room,
    Text,
    Wall,
)
from EstiSketch.geometry.constraints import (
    CONSTRAINT_RULE_TYPES,
    create_parametric_constraint,
    get_constraints_for_ids,
    min_targets_for_rule,
    normalize_constraint_rule_type,
    prune_parametric_constraints,
    remove_parametric_constraint,
    selected_constrainable_ids,
    solve_parametric_constraints,
)
from EstiSketch.project_io import open_project, save_project
from EstiSketch.ui.command_registry import build_command_catalog
from EstiSketch.ui.context_actions import resolve_context_actions


class _MiniCanvas(CanvasStateMixin, CanvasDrawMixin):
    """Minimal canvas stub mixing in real undo/redo and Cairo draw routines."""

    def __init__(self) -> None:
        self.config = config
        self.zoom = 1.0
        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.current_wall = None
        self.drawing_wall = False
        self.rooms: list[Room] = []
        self.current_room_points: list[tuple[float, float]] = []
        self.floor_openings: list[object] = []
        self.current_opening_points: list[tuple[float, float]] = []
        self.fixtures: list[Fixture] = []
        self.columns: list[Column] = []
        self.column_constraints: list[object] = []
        self.parametric_constraints: list[ParametricConstraint] = []
        self.beams: list[Beam] = []
        self.railings: list[Railing] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[list[object]] = []
        self.doors: list[tuple[object, object, float]] = []
        self.windows: list[tuple[object, object, float]] = []
        self.texts: list[Text] = []
        self.dimensions: list[object] = []
        self.circles: list[Circle] = []
        self.arcs: list[object] = []
        self.roofs: list[object] = []
        self.stairs: list[object] = []
        self.blueprints: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.groups: list[object] = []
        self.building_units: list[object] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.north_angle = 0.0
        self.layers: list[Layer] = [Layer(id="layer_default", name="Default")]
        self.active_layer_id = "layer_default"
        self.levels: list[Level] = [Level(id="level_1", name="Level 1")]
        self.active_level_id = "level_1"
        self.existing_ids: list[str] = []
        self.selected_items: list[dict[str, object]] = []
        self.clipboard: list[object] = []
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []
        self.tool_mode = "pointer"
        self.emitted: list[str] = []
        self.redraws = 0
        self._locked_layer_ids: set[str] = set()
        self.scale_factor = 1.0
        self.pan_offset = (0.0, 0.0)
        self.pan_x = 0.0
        self.pan_y = 0.0

    def is_object_on_locked_layer(self, obj: object) -> bool:
        return str(getattr(obj, "layer_id", "")) in self._locked_layer_ids

    def is_selection_item_in_group(self, _item: object) -> bool:
        return False

    def get_selected_groups(self) -> list[object]:
        return []

    def extract_selection_object(self, item: dict[str, object]) -> tuple[str, object]:
        t = str(item.get("type", ""))
        obj = item.get("object")
        if t in ("door", "window") and isinstance(obj, tuple) and len(obj) >= 2:
            return t, obj[1]
        return t, obj

    def queue_draw(self) -> None:
        self.redraws += 1

    def emit(self, signal_name: str, *_args: object) -> None:
        self.emitted.append(signal_name)

    def reset_blueprints(self) -> None:
        self.blueprints.clear()


def test_constraint_dataclass_and_helpers() -> None:
    c1 = ParametricConstraint(rule_type="align_x", target_ids=["a", "b"])
    c2 = ParametricConstraint(rule_type="align_y", target_ids=["a", "c"])
    assert c1.identifier.startswith("constraint")
    assert c1.identifier != c2.identifier
    assert normalize_constraint_rule_type("UNKNOWN") == "align_x"
    assert min_targets_for_rule("equal_spacing_x") == 3
    assert min_targets_for_rule("equal_spacing_y") == 3
    assert min_targets_for_rule("fixed_distance") == 2
    assert len(CONSTRAINT_RULE_TYPES) == 6


def test_align_x_and_align_y_anchor_resolution() -> None:
    canvas = _MiniCanvas()
    col_a = Column(x=10.0, y=20.0)
    col_b = Column(x=50.0, y=80.0)
    canvas.columns.extend([col_a, col_b])

    pc = create_parametric_constraint(canvas, "align_x", [col_a.identifier, col_b.identifier])
    assert pc.rule_type == "align_x"
    assert col_a.x == pytest.approx(10.0)
    assert col_b.x == pytest.approx(10.0)
    assert col_b.y == pytest.approx(80.0)

    col_b.x = 75.0
    solve_parametric_constraints(canvas, moved_ids={col_b.identifier})
    assert col_a.x == pytest.approx(75.0)
    assert col_b.x == pytest.approx(75.0)

    create_parametric_constraint(canvas, "align_y", [col_a.identifier, col_b.identifier])
    assert col_b.y == pytest.approx(20.0)


def test_equal_spacing_auto_and_explicit_pitch() -> None:
    canvas = _MiniCanvas()
    cols = [Column(x=0.0, y=10.0), Column(x=20.0, y=10.0), Column(x=100.0, y=10.0)]
    canvas.columns.extend(cols)

    pc = create_parametric_constraint(
        canvas, "equal_spacing_x", [c.identifier for c in cols]
    )
    assert [c.x for c in cols] == pytest.approx([0.0, 50.0, 100.0])

    pc.value_in = 36.0
    solve_parametric_constraints(canvas, moved_ids={cols[0].identifier})
    assert [c.x for c in cols] == pytest.approx([0.0, 36.0, 72.0])

    # Vertical equal spacing auto-distribute
    cols_y = [Column(x=5.0, y=0.0), Column(x=5.0, y=12.0), Column(x=5.0, y=80.0)]
    canvas.columns.extend(cols_y)
    create_parametric_constraint(
        canvas, "equal_spacing_y", [c.identifier for c in cols_y]
    )
    assert [c.y for c in cols_y] == pytest.approx([0.0, 40.0, 80.0])


def test_fixed_distance_autocapture_and_locked_flip() -> None:
    canvas = _MiniCanvas()
    a = Column(x=0.0, y=0.0)
    b = Column(x=30.0, y=40.0)
    canvas.columns.extend([a, b])

    pc = create_parametric_constraint(canvas, "fixed_distance", [a.identifier, b.identifier])
    assert pc.value_in == pytest.approx(50.0)

    a.x = 10.0
    a.y = 0.0
    solve_parametric_constraints(canvas, moved_ids={a.identifier})
    assert math.hypot(b.x - a.x, b.y - a.y) == pytest.approx(50.0, abs=1e-3)

    # Lock b so dragging/changing b (or setting new distance) moves unlocked a instead.
    b.locked = True
    pc.value_in = 100.0
    bx_before, by_before = b.x, b.y
    solve_parametric_constraints(canvas, moved_ids={a.identifier})
    assert b.x == pytest.approx(bx_before)
    assert b.y == pytest.approx(by_before)
    assert math.hypot(b.x - a.x, b.y - a.y) == pytest.approx(100.0, abs=1e-3)


def test_equal_size_across_object_types() -> None:
    canvas = _MiniCanvas()
    fix_a = Fixture(x=0.0, y=0.0, width=36.0, depth=24.0)
    fix_b = Fixture(x=60.0, y=0.0, width=20.0, depth=18.0)
    col = Column(x=120.0, y=0.0, shape="rectangular", width=8.0, depth=12.0)
    beam = Beam(start=(0.0, 50.0), end=(60.0, 50.0), width=5.5, depth=11.25)
    circ = Circle(center=(200.0, 0.0), radius=10.0)
    wall = Wall(start=(0.0, 100.0), end=(120.0, 100.0), width=4.5, height=96.0)
    canvas.fixtures.extend([fix_a, fix_b])
    canvas.columns.append(col)
    canvas.beams.append(beam)
    canvas.circles.append(circ)
    canvas.wall_sets.append([wall])

    create_parametric_constraint(
        canvas,
        "equal_size",
        [
            fix_a.identifier,
            fix_b.identifier,
            col.identifier,
            beam.identifier,
            circ.identifier,
            wall.identifier,
        ],
    )
    assert (fix_b.width, fix_b.depth) == pytest.approx((36.0, 24.0))
    assert (col.width, col.depth) == pytest.approx((36.0, 24.0))
    assert (beam.width, beam.depth) == pytest.approx((36.0, 24.0))
    assert circ.radius == pytest.approx(18.0)
    assert wall.width == pytest.approx(36.0)


def test_locked_layer_and_pruning_and_validation() -> None:
    canvas = _MiniCanvas()
    c1 = Column(x=0.0, y=0.0, layer_id="layer_default")
    c2 = Column(x=40.0, y=0.0, layer_id="layer_locked")
    canvas._locked_layer_ids.add("layer_locked")
    canvas.columns.extend([c1, c2])

    create_parametric_constraint(canvas, "align_x", [c1.identifier, c2.identifier])
    assert c2.x == pytest.approx(40.0)  # locked layer respected

    with pytest.raises(ValueError):
        create_parametric_constraint(canvas, "equal_spacing_x", [c1.identifier, c2.identifier])
    with pytest.raises(ValueError):
        create_parametric_constraint(canvas, "invalid_rule", [c1.identifier, c2.identifier])

    canvas.columns.remove(c2)
    removed = prune_parametric_constraints(canvas)
    assert removed == 1
    assert canvas.parametric_constraints == []

    # Verify reset_canvas_content clears parametric_constraints
    canvas.columns.extend([c1, c2])
    canvas.parametric_constraints.append(
        ParametricConstraint(rule_type="align_x", target_ids=[c1.identifier, c2.identifier])
    )
    reset_canvas_content(canvas)
    assert canvas.parametric_constraints == []


def test_undo_redo_and_xml_roundtrip_and_legacy_default(tmp_path) -> None:
    canvas = _MiniCanvas()
    a = Column(x=10.0, y=20.0)
    b = Column(x=50.0, y=20.0)
    canvas.columns.extend([a, b])
    canvas.save_state()

    pc = create_parametric_constraint(
        canvas, "fixed_distance", [a.identifier, b.identifier], value_in=40.0, label="Post Gap"
    )
    canvas.save_state()
    assert len(canvas.parametric_constraints) == 1

    canvas.undo()
    assert canvas.parametric_constraints == []
    canvas.redo()
    assert len(canvas.parametric_constraints) == 1
    assert canvas.parametric_constraints[0].label == "Post Gap"

    xml_path = tmp_path / "constraints.xml"
    save_project(canvas, 800, 600, str(xml_path))

    loaded = _MiniCanvas()
    open_project(loaded, str(xml_path))
    assert len(loaded.parametric_constraints) == 1
    restored_pc = loaded.parametric_constraints[0]
    assert restored_pc.identifier == pc.identifier
    assert restored_pc.rule_type == "fixed_distance"
    assert restored_pc.target_ids == [a.identifier, b.identifier]
    assert restored_pc.value_in == pytest.approx(40.0)
    assert restored_pc.label == "Post Gap"
    assert restored_pc.enabled is True

    # Legacy XML without <ParametricConstraints> defaults cleanly to []
    tree = ET.parse(xml_path)
    root = tree.getroot()
    node = root.find("ParametricConstraints")
    assert node is not None
    root.remove(node)
    legacy_path = tmp_path / "legacy.xml"
    tree.write(legacy_path)

    legacy_loaded = _MiniCanvas()
    legacy_loaded.parametric_constraints.append(
        ParametricConstraint(rule_type="align_x", target_ids=["stale_a", "stale_b"])
    )
    open_project(legacy_loaded, str(legacy_path))
    assert legacy_loaded.parametric_constraints == []


def test_cairo_overlay_respects_printing_flag() -> None:
    canvas = _MiniCanvas()
    c1 = Column(x=10.0, y=10.0)
    c2 = Column(x=80.0, y=10.0)
    canvas.columns.extend([c1, c2])
    create_parametric_constraint(canvas, "fixed_distance", [c1.identifier, c2.identifier])
    canvas.selected_items = [{"type": "column", "object": c1}]

    surf_screen = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 100)
    cr_screen = cairo.Context(surf_screen)
    canvas.draw_parametric_constraints(cr_screen, 1.0, printing=False)
    assert any(surf_screen.get_data())

    surf_print = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 100)
    cr_print = cairo.Context(surf_print)
    canvas.draw_parametric_constraints(cr_print, 1.0, printing=True)
    assert not any(surf_print.get_data())


def test_context_action_bar_and_command_palette() -> None:
    canvas = _MiniCanvas()
    c1 = Column(x=0.0, y=0.0)
    c2 = Column(x=36.0, y=0.0)
    c3 = Column(x=72.0, y=0.0)
    txt = Text(x=10.0, y=20.0, content="Note")
    canvas.columns.extend([c1, c2, c3])
    canvas.texts.append(txt)

    # 2 sizable objects -> Align X, Align Y, Lock Distance, Match Size
    canvas.selected_items = [
        {"type": "column", "object": c1},
        {"type": "column", "object": c2},
    ]
    ids2 = {a.action_id for a in resolve_context_actions(canvas).actions}
    assert {"constraint.align_x", "constraint.align_y", "constraint.fixed_distance"}.issubset(ids2)
    assert "constraint.equal_size" in ids2
    assert "constraint.equal_spacing_x" not in ids2

    # 3 objects -> Equal Space X / Y instead of Lock Distance
    canvas.selected_items = [
        {"type": "column", "object": c1},
        {"type": "column", "object": c2},
        {"type": "column", "object": c3},
    ]
    ids3 = {a.action_id for a in resolve_context_actions(canvas).actions}
    assert {"constraint.equal_spacing_x", "constraint.equal_spacing_y"}.issubset(ids3)
    assert "constraint.fixed_distance" not in ids3

    assert selected_constrainable_ids([{"type": "text", "object": txt}]) == [txt.identifier]

    # Command palette entry exists and enables once a constraint is present
    app_stub = SimpleNamespace(
        canvas=canvas,
        view_mode="2d",
        active_plugins=[],
        config=config,
    )
    cmds_before = {c.command_id: c for c in build_command_catalog(app_stub)}
    assert "constraints.solve_all" in cmds_before
    assert cmds_before["constraints.solve_all"].enabled is False

    create_parametric_constraint(canvas, "align_y", [c1.identifier, c2.identifier])
    cmds_after = {c.command_id: c for c in build_command_catalog(app_stub)}
    assert cmds_after["constraints.solve_all"].enabled is True
    assert get_constraints_for_ids(canvas, [c1.identifier])
    assert remove_parametric_constraint(canvas, canvas.parametric_constraints[0].identifier) is True


def test_constraints_properties_section_gtk() -> None:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.properties_constraints import ConstraintsPropertiesSection

    if not Gtk.is_initialized():
        pytest.skip("GTK4 display not available")

    canvas = _MiniCanvas()
    canvas.save_state = MagicMock()
    c1 = Column(x=0.0, y=0.0)
    c2 = Column(x=48.0, y=0.0)
    canvas.columns.extend([c1, c2])
    pc = create_parametric_constraint(canvas, "fixed_distance", [c1.identifier, c2.identifier])

    section = ConstraintsPropertiesSection(canvas)
    section.set_targets([])
    assert section.get_visible() is False

    section.set_targets([{"type": "column", "object": c1}])
    assert section.get_visible() is True
    assert len(section.active_constraints) == 1

    # Walk row widgets: CheckButton, Label, SpinButton, Remove Button
    frame = section.get_first_child()
    rows_box = frame.get_child()
    row = rows_box.get_first_child()
    check = row.get_first_child()
    lbl = check.get_next_sibling()
    spin = lbl.get_next_sibling()
    rm_btn = spin.get_next_sibling()

    check.set_active(False)
    assert pc.enabled is False

    check.set_active(True)
    assert pc.enabled is True

    spin.set_value(72.0)
    assert pc.value_in == pytest.approx(72.0)
    assert math.hypot(c2.x - c1.x, c2.y - c1.y) == pytest.approx(72.0, abs=1e-2)

    rm_btn.emit("clicked")
    assert canvas.parametric_constraints == []
    assert section.get_visible() is False
    assert "content-changed" in canvas.emitted
