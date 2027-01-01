"""Regression tests for Stage 5 module splits, headless boundaries, and shared actions."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from EstiSketch.Canvas import complex_roof as legacy_complex_roof
from EstiSketch.Canvas import roof_solver as legacy_roof_solver
from EstiSketch.Canvas.canvas_draw import CanvasDrawMixin
from EstiSketch.Canvas.events_selection import CanvasSelectionMixin
from EstiSketch.Canvas.selection_context_menu import CanvasContextMenuMixin
from EstiSketch.components import Column
from EstiSketch.Dialogs import properties_dock
from EstiSketch.geometry import roof_complex, roof_polygon, roof_solver, roof_topology
from EstiSketch.ui.context_actions import resolve_context_menu_actions

_SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "EstiSketch"


def _line_count(rel_path: str) -> int:
    return len((_SRC_ROOT / rel_path).read_text(encoding="utf-8").splitlines())


def _imports_in_file(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            found.add(mod)
    return found


def test_oversized_modules_split_below_targets() -> None:
    assert _line_count("Dialogs/properties_dock.py") < 1200
    assert _line_count("Canvas/events_selection.py") < 1500
    assert _line_count("Canvas/canvas_draw.py") < 1200
    assert _line_count("Canvas/roof_solver.py") < 80
    assert _line_count("Canvas/complex_roof.py") < 80


def test_geometry_roof_modules_stay_headless_and_canvas_free() -> None:
    forbidden = ("gi", "gi.repository", "cairo", "bpy", "Canvas", "EstiSketch.Canvas")
    for rel in (
        "geometry/roof_complex.py",
        "geometry/roof_topology.py",
        "geometry/roof_solver.py",
        "geometry/roof_polygon.py",
    ):
        imps = _imports_in_file(_SRC_ROOT / rel)
        for mod in imps:
            assert not any(
                mod == f or mod.startswith(f + ".") for f in forbidden
            ), f"{rel} unexpectedly imports {mod}"


def test_legacy_roof_solver_shims_reexport_geometry_functions() -> None:
    assert legacy_roof_solver.solve_and_clean_roof is roof_topology.solve_and_clean_roof
    assert legacy_roof_solver.extract_3d_roof_planes is roof_topology.extract_3d_roof_planes
    assert legacy_roof_solver.distance_point_to_segment is roof_topology.distance_point_to_segment
    assert legacy_roof_solver.slope_multiplier is roof_topology.slope_multiplier
    assert (
        legacy_complex_roof.calculate_complex_roof_geometry
        is roof_complex.calculate_complex_roof_geometry
    )
    assert legacy_complex_roof.order_walls_into_loop is roof_complex.order_walls_into_loop
    assert legacy_complex_roof.group_opposite_eave_sides is roof_complex.group_opposite_eave_sides
    assert callable(roof_solver.solve_roof_geometry)
    assert callable(roof_polygon.solve_polygon_roof_2d)


def test_properties_dock_reexports_all_widget_classes() -> None:
    expected = (
        "ArcPropertiesWidget",
        "CirclePropertiesWidget",
        "DimensionChainPropertiesWidget",
        "DimensionPropertiesWidget",
        "DoorPropertiesWidget",
        "FixturePropertiesWidget",
        "FloorOpeningPropertiesWidget",
        "GroupPropertiesWidget",
        "LeaderCalloutPropertiesWidget",
        "PolylinePropertiesWidget",
        "PropertiesDock",
        "RoofLinePropertiesWidget",
        "RoofPropertiesWidget",
        "RoomPropertiesWidget",
        "TextPropertiesWidget",
        "WallPropertiesWidget",
        "WindowPropertiesWidget",
        "_notify_canvas_changed",
    )
    for name in expected:
        assert hasattr(properties_dock, name), f"Missing re-export {name}"


def test_canvas_selection_and_draw_mixins_preserve_all_methods() -> None:
    for meth in (
        "_hit_test_wall_widget",
        "_hit_test_stair_at_point",
        "_selection_contains_item",
        "same_selection",
        "get_selectable_items_at_point",
        "show_select_object_submenu",
        "cycle_selection_at_mouse",
        "_handle_pointer_click",
        "on_drag_begin",
        "on_drag_end",
        "on_right_click",
        "_handle_pointer_right_click",
        "_append_registry_context_actions",
        "show_move_to_layer_submenu",
        "show_change_door_type_submenu",
        "show_change_window_type_submenu",
        "toggle_polyline_style",
        "set_ext_int",
        "add_remove_footer",
        "toggle_door_orientation",
        "toggle_door_swing",
        "mirror_dimension_offset",
        "convert_walls_to_curved",
        "convert_walls_to_straight",
    ):
        assert callable(getattr(CanvasSelectionMixin, meth, None)), f"Missing {meth}"

    for meth in (
        "model_to_device",
        "device_to_model",
        "get_visible_model_range",
        "get_major_grid_positions",
        "inches_to_feet_inches",
        "get_2d_palette",
        "on_draw",
        "draw_scene",
        "draw_grid",
        "draw_group_overlays",
        "draw_live_measurements",
        "draw_polar_tracking_guides",
        "draw_smart_guides",
        "draw_inline_measurement_hud",
        "draw_parametric_constraints",
        "draw_snap_indicator",
        "draw_rulers",
        "draw_compass_rose",
        "draw_texts",
        "draw_dimensions",
        "draw_dimension_chains",
        "draw_leader_callouts",
        "draw_stairs",
        "draw_roofs",
        "draw_ghost_level",
    ):
        assert callable(getattr(CanvasDrawMixin, meth, None)), f"Missing {meth}"


def test_shared_context_menu_action_registry_bridge() -> None:
    c1 = Column(x=0.0, y=0.0)
    c2 = Column(x=36.0, y=0.0)
    canvas = SimpleNamespace(
        tool_mode="pointer",
        selected_items=[
            {"type": "column", "object": c1},
            {"type": "column", "object": c2},
        ],
        columns=[c1, c2],
        wall_sets=[],
        walls=[],
        rooms=[],
        doors=[],
        windows=[],
        roofs=[],
        stairs=[],
        floor_openings=[],
        fixtures=[],
        beams=[],
        railings=[],
        dimensions=[],
        groups=[],
        parametric_constraints=[],
        is_object_on_locked_layer=lambda _o: False,
        is_selection_item_in_group=lambda _it: False,
        get_selected_groups=lambda: [],
        extract_selection_object=lambda it: (it["type"], it["object"]),
        add_parametric_constraint_for_selection=lambda _r: None,
    )
    specs = resolve_context_menu_actions(canvas, categories=frozenset({"Constraints"}))
    ids = {s.action_id for s in specs}
    assert {"constraint.align_x", "constraint.align_y", "constraint.fixed_distance"}.issubset(ids)

    filtered = resolve_context_menu_actions(
        canvas,
        categories=frozenset({"Constraints"}),
        exclude_ids=frozenset({"constraint.align_x"}),
    )
    assert "constraint.align_x" not in {s.action_id for s in filtered}

    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk

    if not Gtk.is_initialized():
        pytest.skip("GTK4 display not available")

    host = CanvasContextMenuMixin()
    host.__dict__.update(canvas.__dict__)
    menu_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    pop = Gtk.Popover()
    added = host._append_registry_context_actions(
        menu_box, pop, categories=frozenset({"Constraints"})
    )
    assert added == len(specs)
