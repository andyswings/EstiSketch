"""Headless and GTK4 regression tests for the 2D Contextual Action Bar."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from EstiSketch import config
from EstiSketch.components import (
    Beam,
    Column,
    ColumnConstraint,
    Dimension,
    Door,
    Fixture,
    FloorOpening,
    ObjectGroup,
    Railing,
    Room,
    Stair,
    Wall,
)
from EstiSketch.measurement_utils import set_unit_system
from EstiSketch.roof_components import Roof
from EstiSketch.ui.context_actions import resolve_context_actions


def _stub_canvas(**overrides: object) -> SimpleNamespace:
    """Create a minimal headless canvas stub for pure resolver tests."""
    markings: dict[str, str] = {}
    base: dict[str, object] = {
        "tool_mode": "pointer",
        "selected_items": [],
        "wall_sets": [],
        "walls": [],
        "rooms": [],
        "doors": [],
        "windows": [],
        "roofs": [],
        "stairs": [],
        "floor_openings": [],
        "fixtures": [],
        "columns": [],
        "column_constraints": [],
        "beams": [],
        "railings": [],
        "dimensions": [],
        "groups": [],
        "drawing_wall": False,
        "current_wall": None,
        "wall_curve_mode": False,
        "save_state": MagicMock(),
        "emit": MagicMock(),
        "queue_draw": MagicMock(),
        "is_object_on_locked_layer": lambda _obj: False,
        "is_selection_item_in_group": lambda _it: False,
        "get_selected_groups": lambda: [],
        "extract_selection_object": lambda it: (
            it.get("type", ""),
            it["object"][1]
            if it.get("type") in ("door", "window") and isinstance(it.get("object"), tuple)
            else it.get("object"),
        ),
        "get_walls_marked_for_roof": lambda: markings,
        "mark_walls_as_eave": MagicMock(
            side_effect=lambda ws: markings.update({w.identifier: "eave" for w in ws})
        ),
        "mark_walls_as_gable": MagicMock(
            side_effect=lambda ws: markings.update({w.identifier: "gable" for w in ws})
        ),
        "mark_walls_as_tie_in": MagicMock(
            side_effect=lambda ws: markings.update({w.identifier: "tie_in" for w in ws})
        ),
        "clear_roof_markings": MagicMock(side_effect=markings.clear),
        "generate_roof_from_marked_walls": MagicMock(),
        "generate_shed_roof_from_room": MagicMock(),
        "rotate_shed_roof_direction": MagicMock(),
        "flip_shed_roof_direction": MagicMock(),
        "solve_active_roof": MagicMock(),
        "apply_straighten": MagicMock(),
        "cancel_blueprint_tool": MagicMock(),
        "enter_wall_length": MagicMock(),
        "toggle_wall_curve_mode": MagicMock(),
        "finish_wall_chain": MagicMock(),
        "split_wall": MagicMock(),
        "merge_selected_walls": MagicMock(),
        "join_selected_walls": MagicMock(),
        "separate_walls": MagicMock(),
        "snap_selected_walls_to_nearest_foot": MagicMock(),
        "convert_walls_to_curved": MagicMock(),
        "convert_walls_to_straight": MagicMock(),
        "open_column_array_for_edge": MagicMock(),
        "center_selected_columns_on_door": MagicMock(),
        "remove_column_constraints_for": MagicMock(),
        "flip_selected_beam_cantilevers": MagicMock(),
        "align_selected_beams_to_ceiling": MagicMock(),
        "flip_selected_railings": MagicMock(),
        "toggle_door_orientation": MagicMock(),
        "toggle_door_swing": MagicMock(),
        "mirror_dimension_offset": MagicMock(),
        "group_selected": MagicMock(),
        "ungroup_selected": MagicMock(),
        "rotate_group": MagicMock(),
        "show_rotate_group_dialog": MagicMock(),
        "show_scale_group_dialog": MagicMock(),
        "set_group_locked": MagicMock(),
        "_get_visible_walls": lambda: [],
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def _by_id(state) -> dict[str, object]:
    return {spec.action_id: spec for spec in state.actions}


def test_hidden_when_pointer_idle_with_no_selection() -> None:
    canvas = _stub_canvas(tool_mode="pointer", selected_items=[])
    state = resolve_context_actions(canvas)
    assert state.visible is False
    assert state.actions == ()


def test_design_roof_teaches_workflow_and_updates_with_markings() -> None:
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="w1")
    room = Room([(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)], identifier="r1")
    canvas = _stub_canvas(tool_mode="design_roof", selected_items=[])

    idle = resolve_context_actions(canvas)
    assert idle.visible is True
    assert idle.badge == "Design Roof"
    idle_map = _by_id(idle)
    for aid in ("roof.mark_eave", "roof.mark_gable", "roof.mark_tie_in"):
        assert aid in idle_map
        assert idle_map[aid].enabled is False
    assert "roof.generate" not in idle_map

    canvas.selected_items = [{"type": "wall", "object": w1}]
    sel_wall = resolve_context_actions(canvas)
    wall_map = _by_id(sel_wall)
    assert wall_map["roof.mark_eave"].enabled is True
    wall_map["roof.mark_eave"].callback()

    marked = resolve_context_actions(canvas)
    assert marked.badge == "Design Roof · 1 marked"
    marked_map = _by_id(marked)
    assert marked_map["roof.generate"].label == "Generate Roof (1)"
    assert marked_map["roof.generate"].style == "suggested"
    marked_map["roof.clear_markings"].callback()
    assert "roof.generate" not in _by_id(resolve_context_actions(canvas))

    canvas.selected_items = [{"type": "room", "object": room}]
    room_map = _by_id(resolve_context_actions(canvas))
    assert room_map["roof.shed_from_room"].label == "Shed Roof from Floor"
    room_map["roof.shed_from_room"].callback()
    canvas.generate_shed_roof_from_room.assert_called_once_with(room)


def test_draw_walls_and_straighten_blueprint_actions() -> None:
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="w1")
    canvas = _stub_canvas(tool_mode="draw_walls", drawing_wall=False)
    assert resolve_context_actions(canvas).visible is False

    canvas.drawing_wall = True
    canvas.current_wall = w1
    canvas.walls = []
    state = resolve_context_actions(canvas)
    amap = _by_id(state)
    assert state.badge == "Draw Wall"
    assert amap["wall_draw.exact_length"].enabled is True
    assert amap["wall_draw.curve_mode"].enabled is False
    assert amap["wall_draw.curve_mode"].active is False
    assert amap["wall_draw.finish"].enabled is True

    canvas.walls = [w1]
    canvas.wall_curve_mode = True
    state2 = resolve_context_actions(canvas)
    amap2 = _by_id(state2)
    assert amap2["wall_draw.curve_mode"].enabled is True
    assert amap2["wall_draw.curve_mode"].active is True
    amap2["wall_draw.finish"].callback()
    canvas.finish_wall_chain.assert_called_once()

    bp_canvas = _stub_canvas(tool_mode="straighten_blueprint")
    bp_state = resolve_context_actions(bp_canvas)
    bp_map = _by_id(bp_state)
    assert bp_map["blueprint.apply_straighten"].style == "suggested"
    assert "blueprint.cancel" in bp_map


def test_wall_selection_actions_split_merge_join_snap_and_curve(monkeypatch) -> None:
    set_unit_system("feet_inches")
    try:
        # Single non-whole-foot wall
        w_odd = Wall((0.0, 0.0), (125.0, 0.0), 4.5, 96.0, identifier="w_odd")
        canvas = _stub_canvas(
            wall_sets=[[w_odd]],
            selected_items=[{"type": "wall", "object": w_odd}],
        )
        amap = _by_id(resolve_context_actions(canvas))
        assert "wall.split" in amap
        assert amap["wall.snap_major"].label == "Snap to Nearest Ft"
        assert "wall.to_curved" in amap
        assert "wall.to_straight" not in amap

        # Metric label check
        set_unit_system("meters")
        assert _by_id(resolve_context_actions(canvas))["wall.snap_major"].label == (
            "Snap to Nearest m"
        )
    finally:
        set_unit_system("feet_inches")

    # Curved wall shows Straighten
    w_curved = Wall(
        (0.0, 0.0), (120.0, 0.0), 4.5, 96.0,
        identifier="w_c", is_curved=True, arc_center=(60.0, 60.0), arc_radius=85.0,
    )
    canvas.selected_items = [{"type": "wall", "object": w_curved}]
    c_map = _by_id(resolve_context_actions(canvas))
    assert "wall.to_straight" in c_map
    assert "wall.to_curved" not in c_map

    # Two collinear touching walls show Merge Walls (suggested)
    wa = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="wa")
    wb = Wall((120.0, 0.0), (240.0, 0.0), 4.5, 96.0, identifier="wb")
    canvas.wall_sets = [[wa, wb]]
    canvas.selected_items = [{"type": "wall", "object": wa}, {"type": "wall", "object": wb}]
    m_map = _by_id(resolve_context_actions(canvas))
    assert m_map["wall.merge"].style == "suggested"
    assert "wall.separate" in m_map

    # Two walls in separate wall sets show Join Walls + Group
    canvas.wall_sets = [[wa], [wb]]
    j_map = _by_id(resolve_context_actions(canvas))
    assert "wall.join" in j_map
    assert "group.create" in j_map


def test_object_specific_and_symmetry_actions() -> None:
    col1 = Column(x=10.0, y=10.0, identifier="c1")
    col2 = Column(x=80.0, y=10.0, identifier="c2")
    wall = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="w1")
    door = Door(
        width=36.0, height=80.0, door_type="single", swing="left",
        orientation="inswing", identifier="d1",
    )
    canvas = _stub_canvas(
        selected_items=[
            {"type": "column", "object": col1},
            {"type": "column", "object": col2},
            {"type": "door", "object": (wall, door, 0.5)},
        ]
    )
    sym_state = resolve_context_actions(canvas)
    assert sym_state.badge == "2 Columns + Door"
    sym_map = _by_id(sym_state)
    assert sym_map["column.center_on_opening"].style == "suggested"
    sym_map["column.center_on_opening"].callback()
    canvas.center_selected_columns_on_door.assert_called_once_with("d1", col1, col2)

    # Constrained column offers Remove Symmetry
    canvas.column_constraints = [
        ColumnConstraint(
            constraint_type="center_on_door",
            anchor_id="d1",
            column_a_id="c1",
            column_b_id="c2",
            along_offset=35.0,
            perp_offset=0.0,
            identifier="cc1",
        )
    ]
    canvas.selected_items = [{"type": "column", "object": col1}]
    assert "column.remove_symmetry" in _by_id(resolve_context_actions(canvas))

    # Beam
    beam = Beam(start=(0.0, 0.0), end=(120.0, 0.0), identifier="b1")
    canvas.selected_items = [{"type": "beam", "object": beam}]
    bmap = _by_id(resolve_context_actions(canvas))
    assert "beam.flip_cantilevers" in bmap
    assert "beam.flush_ceiling" in bmap

    # Railing
    rail = Railing(start=(0.0, 0.0), end=(72.0, 0.0), identifier="rl1")
    canvas.selected_items = [{"type": "railing", "object": rail}]
    assert "railing.flip_ends" in _by_id(resolve_context_actions(canvas))

    # Fixture
    fix = Fixture(symbol_type="sofa_3seat", x=20.0, y=20.0, identifier="fx1")
    canvas.selected_items = [{"type": "fixture", "object": fix}]
    fmap = _by_id(resolve_context_actions(canvas))
    assert {"fixture.rotate_ccw", "fixture.rotate_cw", "fixture.snap_wall"} <= set(fmap)
    fmap["fixture.rotate_cw"].callback()
    assert fix.rotation == pytest.approx(90.0)

    # Door
    canvas.selected_items = [{"type": "door", "object": (wall, door, 0.5)}]
    dmap = _by_id(resolve_context_actions(canvas))
    assert {"door.flip_orientation", "door.flip_swing"} <= set(dmap)

    # Dimension
    dim = Dimension(start=(0.0, 0.0), end=(120.0, 0.0), offset=12.0, identifier="dm1")
    canvas.selected_items = [{"type": "dimension", "object": dim}]
    assert "dimension.mirror_offset" in _by_id(resolve_context_actions(canvas))

    # Shed roof
    shed = Roof(identifier="rf1", roof_type="shed")
    canvas.selected_items = [{"type": "roof", "object": shed}]
    rmap = _by_id(resolve_context_actions(canvas))
    assert {"roof.rotate_shed", "roof.flip_shed", "roof.solve"} <= set(rmap)

    # Stair & non-ceiling floor opening
    stair = Stair(start_point=(0.0, 0.0), identifier="st1")
    canvas.selected_items = [{"type": "stair", "object": stair}]
    assert "stair.toggle_cutout_rail" in _by_id(resolve_context_actions(canvas))

    opening = FloorOpening([(0.0, 0.0), (48.0, 0.0), (48.0, 48.0)], identifier="fo1")
    canvas.selected_items = [{"type": "floor_opening", "object": opening}]
    assert "opening.toggle_rail" in _by_id(resolve_context_actions(canvas))

    ceiling_op = FloorOpening(
        [(0.0, 0.0), (48.0, 0.0), (48.0, 48.0)], identifier="fo2", ceiling_only=True
    )
    canvas.selected_items = [{"type": "floor_opening", "object": ceiling_op}]
    assert resolve_context_actions(canvas).visible is False


def test_group_selection_hides_individual_member_actions() -> None:
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="w1")
    fix = Fixture(symbol_type="sofa_3seat", x=20.0, y=20.0, identifier="fx1")
    grp = ObjectGroup(identifier="g1", name="Living Set", member_ids=["w1", "fx1"])
    canvas = _stub_canvas(
        selected_items=[{"type": "wall", "object": w1}, {"type": "fixture", "object": fix}],
        is_selection_item_in_group=lambda _it: True,
        get_selected_groups=lambda: [grp],
    )
    state = resolve_context_actions(canvas)
    assert state.badge == "Group: Living Set"
    gmap = _by_id(state)
    assert {
        "group.rotate_ccw",
        "group.rotate_cw",
        "group.rotate_custom",
        "group.scale",
        "group.toggle_lock",
        "group.ungroup",
    } <= set(gmap)
    assert "wall.split" not in gmap
    assert "fixture.rotate_cw" not in gmap
    assert "group.create" not in gmap


def test_context_action_bar_gtk_end_to_end() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    from EstiSketch.Canvas.canvas_area import CanvasArea
    from EstiSketch.ui.context_action_bar import ContextActionBar

    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    activated_tools: list[str] = []
    bar = ContextActionBar(canvas, on_activate_tool=activated_tools.append)

    assert bar.get_visible() is False

    # Design roof flow
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 4.5, 96.0, identifier="w1", layer_id=canvas.active_layer_id)
    door = Door(
        width=36.0, height=80.0, door_type="single",
        orientation="inswing", swing="left", identifier="d1",
    )
    canvas.wall_sets = [[w1]]
    canvas.doors = [(w1, door, 0.5)]
    canvas.set_tool_mode("design_roof")
    state = bar.refresh()
    assert bar.get_visible() is True
    assert state.badge == "Design Roof"
    assert bar._action_buttons["roof.mark_eave"].get_sensitive() is False

    canvas.selected_items = [{"type": "wall", "object": w1}]
    bar.refresh()
    assert bar._action_buttons["roof.mark_eave"].get_sensitive() is True
    bar._action_buttons["roof.mark_eave"].emit("clicked")
    assert canvas.get_walls_marked_for_roof().get("w1") == "eave"
    assert "roof.generate" in _by_id(bar.refresh())

    # Popover-optional edit actions via bar
    canvas.set_tool_mode("pointer")
    canvas.selected_items = [{"type": "wall", "object": w1}]
    state_w = bar.refresh()
    assert "wall.to_curved" in _by_id(state_w)
    bar._action_buttons["wall.to_curved"].emit("clicked")
    assert w1.is_curved is True

    state_wc = bar.refresh()
    assert "wall.to_straight" in _by_id(state_wc)
    bar._action_buttons["wall.to_straight"].emit("clicked")
    assert w1.is_curved is False

    canvas.selected_items = [{"type": "wall", "object": w1}]
    bar.refresh()
    bar._action_buttons["wall.split"].emit("clicked")
    assert len(canvas.wall_sets[0]) == 2

    canvas.selected_items = [{"type": "door", "object": (canvas.wall_sets[0][0], door, 0.5)}]
    bar.refresh()
    bar._action_buttons["door.flip_orientation"].emit("clicked")
    assert door.orientation == "outswing"
    bar._action_buttons["door.flip_swing"].emit("clicked")
    assert door.swing == "right"

    # Room -> Columns Along Edge routes through on_activate_tool
    room = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        identifier="r1",
        layer_id=canvas.active_layer_id,
    )
    canvas.selected_items = [{"type": "room", "object": room}]
    bar.refresh()
    bar._action_buttons["room.columns_along_edge"].emit("clicked")
    assert activated_tools == ["add_column_array"]

    # finish_wall_chain helper
    canvas.set_tool_mode("draw_walls")
    canvas.drawing_wall = True
    w_new = Wall(
        (0.0, 0.0), (96.0, 0.0), 4.5, 96.0,
        identifier="w_new", layer_id=canvas.active_layer_id,
    )
    canvas.walls = [w_new]
    canvas.current_wall = w_new
    assert canvas.finish_wall_chain() is True
    assert canvas.drawing_wall is False
    assert canvas.walls == []
    assert [w_new] in canvas.wall_sets


def test_css_color_tokens_resolve_in_light_and_dark_themes() -> None:
    """Ensure no undefined libadwaita @*_color tokens are used in GTK4 CSS strings."""
    import re
    from pathlib import Path

    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    from EstiSketch.Dialogs.properties_chrome import _CHROME_CSS
    from EstiSketch.View3D.viewport import _HUD_CSS
    from EstiSketch.ui.command_palette import _PALETTE_CSS
    from EstiSketch.ui.context_action_bar import _BAR_CSS

    tokens: set[str] = set()
    token_re = re.compile(r"@([a-z_]+_color)\b")
    for css in (_BAR_CSS, _HUD_CSS, _PALETTE_CSS, _CHROME_CSS):
        tokens.update(token_re.findall(css))

    src_root = Path(__file__).resolve().parent.parent / "src" / "EstiSketch"
    for py_file in src_root.rglob("*.py"):
        text = py_file.read_text(encoding="utf-8", errors="ignore")
        tokens.update(token_re.findall(text))

    assert tokens, "expected at least one GTK CSS @*_color token"

    settings = Gtk.Settings.get_default()
    assert settings is not None
    orig_dark = bool(settings.get_property("gtk-application-prefer-dark-theme"))
    try:
        for dark in (False, True):
            settings.set_property("gtk-application-prefer-dark-theme", dark)
            win = Gtk.Window()
            ctx = win.get_style_context()
            missing = sorted(tok for tok in tokens if not ctx.lookup_color(tok)[0])
            assert not missing, f"undefined GTK4 color tokens (dark={dark}): {missing}"
            win.destroy()
    finally:
        settings.set_property("gtk-application-prefer-dark-theme", orig_dark)
