"""Headless GTK tests for metric/imperial unit switching across property panels and dialogs."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Dialogs.column_array_dialog import ColumnArrayDialog  # noqa: E402
from EstiSketch.Dialogs.fixture_browser import KitchenLayoutDialog  # noqa: E402
from EstiSketch.Dialogs.properties_annotations import (  # noqa: E402
    DimensionChainPropertiesWidget,
    DimensionPropertiesWidget,
)
from EstiSketch.Dialogs.properties_beam import BeamPropertiesWidget  # noqa: E402
from EstiSketch.Dialogs.properties_column import ColumnPropertiesWidget  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.Dialogs.properties_fixture import FixturePropertiesWidget  # noqa: E402
from EstiSketch.Dialogs.properties_group import GroupPropertiesWidget  # noqa: E402
from EstiSketch.Dialogs.properties_openings import (  # noqa: E402
    DoorPropertiesWidget,
    WindowPropertiesWidget,
)
from EstiSketch.Dialogs.properties_railing import RailingPropertiesWidget  # noqa: E402
from EstiSketch.Dialogs.properties_room import (  # noqa: E402
    FloorOpeningPropertiesWidget,
    RoomPropertiesWidget,
)
from EstiSketch.Dialogs.properties_shapes import (  # noqa: E402
    ArcPropertiesWidget,
    CirclePropertiesWidget,
)
from EstiSketch.Dialogs.properties_stair import StairPropertiesWidget  # noqa: E402
from EstiSketch.Dialogs.properties_wall import WallPropertiesWidget  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    Arc,
    Beam,
    Circle,
    Column,
    Dimension,
    DimensionChain,
    Door,
    Fixture,
    FloorOpening,
    ObjectGroup,
    Railing,
    Room,
    Stair,
    Wall,
    Window,
)
from EstiSketch.measurement_utils import (  # noqa: E402
    MeasurementConverter,
    inches_to_unit,
    set_unit_system,
    unit_suffix,
)
from EstiSketch.ui.context_action_bar import ContextActionBar  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_units() -> Iterator[None]:
    set_unit_system("feet_inches")
    yield
    set_unit_system("feet_inches")


def _combo_texts(combo: Gtk.ComboBoxText) -> list[str]:
    model = combo.get_model()
    if model is None:
        return []
    return [str(model.get_value(row.iter, 0)) for row in model]


def _make_canvas() -> CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS.copy())
    return CanvasArea(cfg)


def test_wall_properties_metric_presets_and_no_mutation_on_refresh() -> None:
    canvas = _make_canvas()
    canvas.save_state = MagicMock()
    wall = Wall(
        start=(0.0, 0.0),
        end=(120.0, 0.0),
        width=5.5,
        height=96.0,
        height_at_end=96.0,
        is_curved=True,
        arc_center=(60.0, (120.0**2 - 60.0**2) ** 0.5),
        arc_radius=120.0,
        identifier="w-metric-1",
    )
    wall.footer_left_offset = 6.0
    wall.footer_right_offset = 6.0
    wall.footer_depth = 8.0
    wall.stud_spacing = 16.0
    widget = WallPropertiesWidget()
    widget.canvas = canvas
    widget.set_wall(wall)

    # Imperial defaults stay unchanged
    assert "2x6 wall" in _combo_texts(widget.thickness_combo)[1]
    assert '6"' in _combo_texts(widget.footer_left_combo)[5]
    assert '8"' in _combo_texts(widget.footer_depth_combo)[0]
    assert "Colonial (4.5\")" in _combo_texts(widget.baseboard_profile_combo)

    canvas.save_state.reset_mock()
    for system in ("meters", "centimeters", "millimeters"):
        set_unit_system(system)
        widget.refresh_unit_labels()
        suf = unit_suffix(system)

        assert suf in _combo_texts(widget.thickness_combo)[1]
        assert suf in _combo_texts(widget.height_combo)[0]
        assert suf in _combo_texts(widget.height_end_combo)[0]
        assert suf in _combo_texts(widget.footer_left_combo)[5]
        assert suf in _combo_texts(widget.footer_right_combo)[5]
        assert suf in _combo_texts(widget.footer_depth_combo)[0]
        assert suf in _combo_texts(widget.stud_combo)[1]

        # Molding and tile zone combos update to metric labels
        bb_texts = _combo_texts(widget.baseboard_profile_combo)
        assert any(t.startswith("Colonial (") and suf in t for t in bb_texts)
        crown_texts = _combo_texts(widget.left_crown_combo)
        assert any(suf in t for t in crown_texts)
        rail_texts = _combo_texts(widget.left_chair_rail_combo)
        assert any(suf in t for t in rail_texts)
        tile_texts = _combo_texts(widget.left_tile_zone_combo)
        assert any(suf in t for t in tile_texts)

        # Curve radius / sagitta / arc length reflect metric units
        assert widget._radius_adapter.spin.get_value() == pytest.approx(
            inches_to_unit(120.0, system), rel=1e-2, abs=0.05
        )
        assert suf in widget._radius_adapter.label.get_label()
        assert suf in widget._sagitta_adapter.label.get_label()
        assert suf in widget.arc_length_label.get_text()

        # Zero model mutation and zero undo saves during unit refresh
        assert wall.width == pytest.approx(5.5)
        assert wall.height == pytest.approx(96.0)
        assert wall.footer_left_offset == pytest.approx(6.0)
        assert wall.footer_right_offset == pytest.approx(6.0)
        assert wall.footer_depth == pytest.approx(8.0)
        assert wall.stud_spacing == pytest.approx(16.0)
        assert wall.arc_radius == pytest.approx(120.0)
        canvas.save_state.assert_not_called()

    # Selecting presets in metric mode uses index-based lookup and stores canonical inches
    set_unit_system("meters")
    widget.refresh_unit_labels()
    widget.thickness_combo.set_active(0)  # 3.5"
    widget.height_combo.set_active(1)  # 9 ft -> 108"
    widget.footer_left_combo.set_active(2)  # 3.0"
    widget.footer_right_combo.set_active(3)  # 4.0"
    widget.footer_depth_combo.set_active(2)  # 12.0"
    widget.stud_combo.set_active(2)  # 24.0"

    assert wall.width == pytest.approx(3.5)
    assert wall.height == pytest.approx(108.0)
    assert wall.footer_left_offset == pytest.approx(3.0)
    assert wall.footer_right_offset == pytest.approx(4.0)
    assert wall.footer_depth == pytest.approx(12.0)
    assert wall.stud_spacing == pytest.approx(24.0)


def test_window_and_door_properties_metric_presets_and_casings() -> None:
    canvas = _make_canvas()
    canvas.save_state = MagicMock()
    wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=5.5, height=96.0, identifier="w-op-1")
    win = Window(width=36.0, height=48.0, window_type="double_hung", identifier="win-1")
    door = Door(
        door_type="single",
        width=32.0,
        height=80.0,
        swing="left",
        orientation="inswing",
        identifier="door-1",
    )

    win_widget = WindowPropertiesWidget()
    win_widget.canvas = canvas
    win_widget.set_window([(wall, win, 0.5)])

    door_widget = DoorPropertiesWidget()
    door_widget.canvas = canvas
    door_widget.set_door([(wall, door, 0.25)])

    canvas.save_state.reset_mock()
    set_unit_system("centimeters")
    win_widget.refresh_unit_labels()
    door_widget.refresh_unit_labels()

    assert "cm" in _combo_texts(win_widget.width_combo)[0]
    assert "cm" in _combo_texts(win_widget.height_combo)[0]
    assert "cm" in win_widget._elevation_adapter.label.get_label()
    assert any("cm" in t for t in _combo_texts(win_widget.casing_profile_combo))
    assert "cm" in _combo_texts(door_widget.width_combo)[0]
    assert "cm" in _combo_texts(door_widget.height_combo)[0]
    assert any("cm" in t for t in _combo_texts(door_widget.casing_profile_combo))
    assert win.width == pytest.approx(36.0)
    assert win.height == pytest.approx(48.0)
    assert win_widget._elevation_adapter.get_inches() == pytest.approx(36.0)
    assert door.width == pytest.approx(32.0)
    assert door.height == pytest.approx(80.0)
    canvas.save_state.assert_not_called()

    # Preset selection works via index in metric mode
    win_widget.width_combo.set_active(0)
    win_widget.height_combo.set_active(0)
    door_widget.width_combo.set_active(0)
    door_widget.height_combo.set_active(0)
    assert win.width == pytest.approx(win_widget.available_widths[0])
    assert win.height == pytest.approx(win_widget.available_heights[0])
    assert door.width == pytest.approx(door_widget.available_widths[0])
    assert door.height == pytest.approx(door_widget.available_heights[0])


def test_room_and_floor_opening_metric_ui_and_skid_spacing_edit() -> None:
    canvas = _make_canvas()
    canvas.save_state = MagicMock()
    room = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 120.0), (0.0, 120.0)],
        identifier="r-metric-1",
    )
    room.slab_thickness = 6.0
    room.skid_spacing = 48.0
    opening = FloorOpening(
        points=[(12.0, 12.0), (48.0, 12.0), (48.0, 48.0), (12.0, 48.0)],
        rail_height=36.0,
        identifier="fo-metric-1",
    )

    room_widget = RoomPropertiesWidget()
    room_widget.canvas = canvas
    room_widget.set_room(room)

    fo_widget = FloorOpeningPropertiesWidget()
    fo_widget.canvas = canvas
    fo_widget.set_opening([opening])

    canvas.save_state.reset_mock()
    set_unit_system("millimeters")
    room_widget.refresh_unit_labels()
    fo_widget.refresh_unit_labels()

    assert "mm" in _combo_texts(room_widget.thickness_combo)[1]
    assert any("mm" in t for t in _combo_texts(room_widget.pattern_combo))
    assert any("mm" in t for t in _combo_texts(room_widget.room_baseboard_profile_combo))
    assert any("mm" in t for t in _combo_texts(room_widget.room_crown_combo))
    assert any("mm" in t for t in _combo_texts(room_widget.room_chair_rail_combo))
    assert "mm" in fo_widget._rail_height_adapter.label.get_label()
    assert room.slab_thickness == pytest.approx(6.0)
    assert room.skid_spacing == pytest.approx(48.0)
    assert opening.rail_height == pytest.approx(36.0)
    canvas.save_state.assert_not_called()

    # Selecting slab preset by index in metric mode writes canonical inches
    room_widget.thickness_combo.set_active(2)  # 8.0"
    assert room.slab_thickness == pytest.approx(8.0)

    # Editing skid spacing spin commits converted canonical inches (was get_inches() bug)
    room_widget._skid_spacing_adapter.spin.set_value(inches_to_unit(60.0, "millimeters"))
    assert room.skid_spacing == pytest.approx(60.0, abs=0.2)


def test_structural_fixture_stair_group_metric_refresh() -> None:
    canvas = _make_canvas()
    canvas.save_state = MagicMock()

    beam = Beam(start=(0.0, 0.0), end=(120.0, 0.0), width=5.5, depth=11.25, elevation=96.0)
    col = Column(x=60.0, y=60.0, width=6.0, depth=6.0, height=96.0)
    fix = Fixture(
        symbol_type="base_cabinet",
        x=24.0,
        y=24.0,
        width=36.0,
        depth=24.0,
        height=34.5,
    )
    rail = Railing(start=(0.0, 0.0), end=(96.0, 0.0), height=36.0)
    stair = Stair(start_point=(0.0, 0.0), width=42.0, tread_depth=10.5, total_rise=108.0)
    grp = ObjectGroup(identifier="g-1", name="Test Group")

    beam_w = BeamPropertiesWidget()
    beam_w.canvas = canvas
    beam_w.set_beams([beam])

    col_w = ColumnPropertiesWidget()
    col_w.canvas = canvas
    col_w.set_columns([col])

    fix_w = FixturePropertiesWidget()
    fix_w.canvas = canvas
    fix_w.set_fixtures([fix])

    rail_w = RailingPropertiesWidget()
    rail_w.canvas = canvas
    rail_w.set_railings([rail])

    stair_w = StairPropertiesWidget()
    stair_w.canvas = canvas
    stair_w.set_stairs([stair])

    group_w = GroupPropertiesWidget()
    group_w.canvas = canvas
    group_w.set_groups([grp], canvas)

    canvas.save_state.reset_mock()
    set_unit_system("meters")
    for w in (beam_w, col_w, fix_w, rail_w, stair_w, group_w):
        w.refresh_unit_labels()

    assert "m" in beam_w._width_adapter.label.get_label()
    assert "m" in beam_w._depth_adapter.label.get_label()
    assert "m" in col_w._width_adapter.label.get_label()
    assert "m" in col_w._height_adapter.label.get_label()
    assert "m" in fix_w._width_adapter.label.get_label()
    assert "m" in fix_w._elev_adapter.label.get_label()
    assert "m" in rail_w._height_adapter.label.get_label()
    assert "m" in rail_w._post_spacing_adapter.label.get_label()
    assert "m" in stair_w._width_adapter.label.get_label()
    assert "m" in stair_w._tread_adapter.label.get_label()
    assert "(m)" in group_w._move_hdr.get_label()
    assert group_w._dx_adapter._current_unit == "meters"
    assert group_w._dy_adapter._current_unit == "meters"
    assert beam.depth == pytest.approx(11.25)
    assert col.height == pytest.approx(96.0)
    assert fix.width == pytest.approx(36.0)
    assert rail.height == pytest.approx(36.0)
    assert stair.width == pytest.approx(42.0)
    canvas.save_state.assert_not_called()


def test_annotations_and_shapes_metric_refresh_and_editing() -> None:
    canvas = _make_canvas()
    canvas.save_state = MagicMock()

    dim = Dimension(start=(0.0, 0.0), end=(100.0, 0.0), offset=12.0)
    chain = DimensionChain(
        points=[(0.0, 0.0), (60.0, 0.0), (120.0, 0.0)],
        offset=18.0,
        summary_offset=16.0,
    )
    circle = Circle(center=(0.0, 0.0), radius=24.0)
    arc = Arc(center=(0.0, 0.0), radius=36.0, start_angle=0.0, end_angle=1.57)

    dim_w = DimensionPropertiesWidget()
    dim_w.canvas = canvas
    dim_w.set_dimension(dim)

    chain_w = DimensionChainPropertiesWidget()
    chain_w.canvas = canvas
    chain_w.set_chain(chain)

    circle_w = CirclePropertiesWidget()
    circle_w.canvas = canvas
    circle_w.set_circle([circle])

    arc_w = ArcPropertiesWidget()
    arc_w.canvas = canvas
    arc_w.set_arc([arc])

    canvas.save_state.reset_mock()
    set_unit_system("meters")
    dim_w.refresh_unit_labels()
    chain_w.refresh_unit_labels()
    circle_w.refresh_unit_labels()
    arc_w.refresh_unit_labels()

    assert "m" in dim_w.measurement_label.get_text()
    assert "m" in chain_w.measurement_label.get_text()
    assert "(m)" in chain_w._offset_adapter.label.get_label()
    assert "(m)" in chain_w._summary_offset_adapter.label.get_label()
    assert "(m)" in circle_w._radius_adapter.label.get_label()
    assert "(m)" in arc_w._radius_adapter.label.get_label()
    assert circle_w._radius_adapter.spin.get_value() == pytest.approx(
        inches_to_unit(24.0, "meters"), abs=0.02
    )
    assert arc_w._radius_adapter.spin.get_value() == pytest.approx(
        inches_to_unit(36.0, "meters"), abs=0.02
    )
    assert circle.radius == pytest.approx(24.0)
    assert arc.radius == pytest.approx(36.0)
    assert chain.offset == pytest.approx(18.0)
    assert chain.summary_offset == pytest.approx(16.0)
    canvas.save_state.assert_not_called()

    # Initial widgets created in metric mode do not display "0' 0\""
    fresh_dim = DimensionPropertiesWidget()
    fresh_chain = DimensionChainPropertiesWidget()
    expected_zero = MeasurementConverter.format_measurement(0.0, use_fraction=False)
    assert fresh_dim.measurement_label.get_text() == expected_zero
    assert fresh_chain.measurement_label.get_text() == expected_zero

    # Editing in metric mode stores canonical inches
    circle_w._radius_adapter.spin.set_value(inches_to_unit(48.0, "meters"))
    arc_w._radius_adapter.spin.set_value(inches_to_unit(60.0, "meters"))
    chain_w._offset_adapter.spin.set_value(inches_to_unit(24.0, "meters"))
    chain_w._summary_offset_adapter.spin.set_value(inches_to_unit(30.0, "meters"))
    assert circle.radius == pytest.approx(48.0, abs=0.2)
    assert arc.radius == pytest.approx(60.0, abs=0.2)
    assert chain.offset == pytest.approx(24.0, abs=0.2)
    assert chain.summary_offset == pytest.approx(30.0, abs=0.2)


def test_secondary_dialogs_and_context_bar_metric_mode() -> None:
    canvas = _make_canvas()
    set_unit_system("meters")

    kitchen_dlg = KitchenLayoutDialog(None, canvas)
    assert "(m)" in kitchen_dlg._run_a_adapter.label.get_label()
    assert "(m)" in kitchen_dlg._run_b_adapter.label.get_label()
    kitchen_dlg._run_a_adapter.spin.set_value(inches_to_unit(144.0, "meters"))
    kitchen_dlg._run_b_adapter.spin.set_value(inches_to_unit(120.0, "meters"))
    cfg = kitchen_dlg.get_config()
    assert cfg["run_a"] == pytest.approx(144.0, abs=0.5)
    assert cfg["run_b"] == pytest.approx(120.0, abs=0.5)
    kitchen_dlg.destroy()

    col_dlg = ColumnArrayDialog(None, edge_length=240.0)
    assert "(m)" in col_dlg._spacing_adapter.label.get_label()
    assert "(m)" in col_dlg._inset_adapter.label.get_label()
    assert "(m," in col_dlg._offset_adapter.label.get_label()
    assert "(m)" in col_dlg._width_adapter.label.get_label()
    assert "(m)" in col_dlg._depth_adapter.label.get_label()
    assert "(m)" in col_dlg._height_adapter.label.get_label()
    col_dlg.destroy()

    wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=5.5, height=96.0, identifier="w-cb-1")
    canvas.wall_sets = [[wall]]
    canvas.selected_items = [{"type": "wall", "object": wall}]
    bar = ContextActionBar(canvas)
    bar.refresh()
    if bar._inline_length_entry is not None:
        assert "m" in (bar._inline_length_entry.get_placeholder_text() or "")


def test_properties_dock_refresh_unit_labels_propagates_to_all_pages() -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS.copy())
    canvas = CanvasArea(cfg)
    dock = PropertiesDock(canvas, cfg)

    set_unit_system("centimeters")
    dock._refresh_unit_labels()

    assert "cm" in dock.wall_page._radius_adapter.label.get_label()
    assert "cm" in dock.dimension_chain_page._offset_adapter.label.get_label()
    assert "cm" in dock.dimension_chain_page._summary_offset_adapter.label.get_label()
    assert "cm" in dock.circle_page._radius_adapter.label.get_label()
    assert "cm" in dock.arc_page._radius_adapter.label.get_label()
    assert "cm" in dock.dimension_page.measurement_label.get_text()
    assert "cm" in dock.dimension_chain_page.measurement_label.get_text()
