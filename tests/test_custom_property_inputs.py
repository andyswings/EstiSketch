"""Tests for custom numeric input rows across Window, Door, and Wall property editors."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from EstiSketch.components import Door, Wall, Window
from EstiSketch.Dialogs.properties_openings import (
    DoorPropertiesWidget,
    WindowPropertiesWidget,
)
from EstiSketch.Dialogs.properties_wall import WallPropertiesWidget
from EstiSketch.measurement_utils import get_unit_system, set_unit_system


def _make_stub_canvas() -> SimpleNamespace:
    saves: list[int] = []
    return SimpleNamespace(
        saves=saves,
        save_state=lambda: saves.append(1),
        queue_draw=lambda: None,
        recalculate_roofs_for_wall=lambda _wid: None,
        emit=lambda *_args: None,
    )


def test_window_custom_width_and_height() -> None:
    """Window width/height 'Custom' entries reveal spins, save values, and reload cleanly."""
    canvas = _make_stub_canvas()
    widget = WindowPropertiesWidget()
    widget.canvas = canvas

    wall = Wall((0, 0), (120, 0), 5.5, 96.0, identifier="w-1")
    win = Window(36.0, 48.0, "double-hung", identifier="win-1")
    widget.set_window((wall, win, 0.5))

    assert widget.custom_width_row.get_visible() is False
    assert widget.custom_height_row.get_visible() is False

    # Switching to "Custom" reveals row seeded to current width without mutating/saving yet
    saves_before = len(canvas.saves)
    widget.width_combo.set_active(len(widget.available_widths))
    assert widget.width_combo.get_active_text() == "Custom"
    assert widget.custom_width_row.get_visible() is True
    assert widget.custom_width_spin.get_value() == pytest.approx(36.0)
    assert win.width == pytest.approx(36.0)
    assert len(canvas.saves) == saves_before

    # Editing custom width updates model and saves
    widget.custom_width_spin.set_value(41.5)
    assert win.width == pytest.approx(41.5)
    assert len(canvas.saves) > saves_before

    # Switching height to "Custom" and editing to fractional value
    widget.height_combo.set_active(len(widget.available_heights))
    assert widget.height_combo.get_active_text() == "Custom"
    assert widget.custom_height_row.get_visible() is True
    assert widget.custom_height_spin.get_value() == pytest.approx(48.0)
    widget.custom_height_spin.set_value(53.25)
    assert win.height == pytest.approx(53.25)

    # Reloading window preserves "Custom" selection and exact decimal values
    widget.set_window((wall, win, 0.5))
    assert widget.width_combo.get_active_text() == "Custom"
    assert widget.custom_width_row.get_visible() is True
    assert widget.custom_width_spin.get_value() == pytest.approx(41.5)
    assert widget.height_combo.get_active_text() == "Custom"
    assert widget.custom_height_row.get_visible() is True
    assert widget.custom_height_spin.get_value() == pytest.approx(53.25)

    # Switching back to a preset hides the custom row and applies preset width
    idx_30 = widget.available_widths.index(30.0)
    widget.width_combo.set_active(idx_30)
    assert widget.custom_width_row.get_visible() is False
    assert win.width == pytest.approx(30.0)


def test_door_custom_width_and_height_and_pocket_readout() -> None:
    """Door width/height 'Custom' entries update door dims, pocket readout, and reload."""
    canvas = _make_stub_canvas()
    widget = DoorPropertiesWidget()
    widget.canvas = canvas

    wall = Wall((0, 0), (160, 0), 5.5, 96.0, identifier="w-1")
    door = Door("pocket", 36.0, 80.0, "left", "inswing", identifier="d-1")
    widget.set_door((wall, door, 0.5))

    assert widget.custom_width_row.get_visible() is False
    assert widget.custom_height_row.get_visible() is False
    assert widget.pocket_width_row.get_visible() is True
    assert '74"' in widget.pocket_width_label.get_text()

    # Select Custom width and edit to 34.5"
    widget.width_combo.set_active(len(widget.available_widths))
    assert widget.width_combo.get_active_text() == "Custom"
    assert widget.custom_width_row.get_visible() is True
    assert widget.custom_width_spin.get_value() == pytest.approx(36.0)
    widget.custom_width_spin.set_value(34.5)
    assert door.width == pytest.approx(34.5)
    # 2 * 34.5 + 2 = 71"
    assert '71"' in widget.pocket_width_label.get_text()

    # Select Custom height and edit to 86.0"
    widget.height_combo.set_active(len(widget.available_heights))
    assert widget.height_combo.get_active_text() == "Custom"
    assert widget.custom_height_row.get_visible() is True
    assert widget.custom_height_spin.get_value() == pytest.approx(80.0)
    widget.custom_height_spin.set_value(86.0)
    assert door.height == pytest.approx(86.0)

    # Also verify exact pocket frame width at 34.0" -> 70"
    widget.custom_width_spin.set_value(34.0)
    assert door.width == pytest.approx(34.0)
    assert '70"' in widget.pocket_width_label.get_text()

    # Restore fractional width and reload
    door.width = 34.5
    widget.set_door((wall, door, 0.5))
    assert widget.width_combo.get_active_text() == "Custom"
    assert widget.custom_width_row.get_visible() is True
    assert widget.custom_width_spin.get_value() == pytest.approx(34.5)
    assert widget.height_combo.get_active_text() == "Custom"
    assert widget.custom_height_row.get_visible() is True
    assert widget.custom_height_spin.get_value() == pytest.approx(86.0)

    # Switching back to preset hides custom rows
    widget.width_combo.set_active(widget.available_widths.index(32.0))
    assert widget.custom_width_row.get_visible() is False
    assert door.width == pytest.approx(32.0)
    assert '66"' in widget.pocket_width_label.get_text()

    widget.height_combo.set_active(widget.available_heights.index(80.0))
    assert widget.custom_height_row.get_visible() is False
    assert door.height == pytest.approx(80.0)


def test_wall_custom_thickness_footer_and_stud_spacing() -> None:
    """Wall thickness, footer offsets/depth, and stud spacing support Custom entry."""
    canvas = _make_stub_canvas()
    widget = WallPropertiesWidget()
    widget.canvas = canvas

    wall = Wall((0, 0), (144, 0), 5.5, 96.0, identifier="wall-1")
    wall.footer = True
    wall.footer_left_offset = 6.0
    wall.footer_right_offset = 6.0
    wall.footer_depth = 8.0
    wall.stud_spacing = 16.0
    widget.set_wall(wall)

    assert widget.custom_thickness_row.get_visible() is False
    assert widget.custom_footer_left_row.get_visible() is False
    assert widget.custom_footer_right_row.get_visible() is False
    assert widget.custom_footer_depth_row.get_visible() is False
    assert widget.custom_stud_row.get_visible() is False

    # Switch each combo to Custom and verify seeding without mutation
    widget.thickness_combo.set_active(len(widget.available_thicknesses))
    assert widget.custom_thickness_row.get_visible() is True
    assert widget.custom_thickness_spin.get_value() == pytest.approx(5.5)
    assert wall.width == pytest.approx(5.5)

    widget.footer_left_combo.set_active(len(widget.available_footer_offsets))
    assert widget.custom_footer_left_row.get_visible() is True
    assert widget.custom_footer_left_spin.get_value() == pytest.approx(6.0)

    widget.footer_right_combo.set_active(len(widget.available_footer_offsets))
    assert widget.custom_footer_right_row.get_visible() is True
    assert widget.custom_footer_right_spin.get_value() == pytest.approx(6.0)

    widget.footer_depth_combo.set_active(len(widget.available_footer_depths))
    assert widget.custom_footer_depth_row.get_visible() is True
    assert widget.custom_footer_depth_spin.get_value() == pytest.approx(8.0)

    widget.stud_combo.set_active(len(widget.available_stud_spacings))
    assert widget.custom_stud_row.get_visible() is True
    assert widget.custom_stud_spin.get_value() == pytest.approx(16.0)

    # Enter custom values
    widget.custom_thickness_spin.set_value(9.25)
    widget.custom_footer_left_spin.set_value(8.5)
    widget.custom_footer_right_spin.set_value(4.25)
    widget.custom_footer_depth_spin.set_value(14.0)
    widget.custom_stud_spin.set_value(19.2)

    assert wall.width == pytest.approx(9.25)
    assert wall.footer_left_offset == pytest.approx(8.5)
    assert wall.footer_right_offset == pytest.approx(4.25)
    assert wall.footer_depth == pytest.approx(14.0)
    assert wall.stud_spacing == pytest.approx(19.2)

    # Reload wall and verify Custom selections and exact custom spin values
    widget.set_wall(wall)
    assert widget.thickness_combo.get_active_text() == "Custom"
    assert widget.custom_thickness_row.get_visible() is True
    assert widget.custom_thickness_spin.get_value() == pytest.approx(9.25)

    assert widget.footer_left_combo.get_active_text() == "Custom"
    assert widget.custom_footer_left_row.get_visible() is True
    assert widget.custom_footer_left_spin.get_value() == pytest.approx(8.5)

    assert widget.footer_right_combo.get_active_text() == "Custom"
    assert widget.custom_footer_right_row.get_visible() is True
    assert widget.custom_footer_right_spin.get_value() == pytest.approx(4.25)

    assert widget.footer_depth_combo.get_active_text() == "Custom"
    assert widget.custom_footer_depth_row.get_visible() is True
    assert widget.custom_footer_depth_spin.get_value() == pytest.approx(14.0)

    assert widget.stud_combo.get_active_text() == "Custom"
    assert widget.custom_stud_row.get_visible() is True
    assert widget.custom_stud_spin.get_value() == pytest.approx(19.2)

    # Switch each back to a preset and verify custom rows hide
    widget.thickness_combo.set_active(0)  # 3.5"
    assert widget.custom_thickness_row.get_visible() is False
    assert wall.width == pytest.approx(3.5)

    widget.footer_left_combo.set_active(3)  # 4"
    assert widget.custom_footer_left_row.get_visible() is False
    assert wall.footer_left_offset == pytest.approx(4.0)

    widget.footer_right_combo.set_active(1)  # 2"
    assert widget.custom_footer_right_row.get_visible() is False
    assert wall.footer_right_offset == pytest.approx(2.0)

    widget.footer_depth_combo.set_active(2)  # 12"
    assert widget.custom_footer_depth_row.get_visible() is False
    assert wall.footer_depth == pytest.approx(12.0)

    widget.stud_combo.set_active(2)  # 24"
    assert widget.custom_stud_row.get_visible() is False
    assert wall.stud_spacing == pytest.approx(24.0)


def test_custom_spin_unit_switching() -> None:
    """Custom spin adapters convert between imperial and metric and store canonical inches."""
    prev_unit = get_unit_system()
    try:
        set_unit_system("feet_inches")
        canvas = _make_stub_canvas()
        wall = Wall((0, 0), (144, 0), 9.25, 102.0, identifier="wall-u")
        wall.footer = True
        wall.footer_left_offset = 8.5
        wall.footer_right_offset = 4.25
        wall.footer_depth = 14.0
        wall.stud_spacing = 19.2
        win = Window(40.0, 50.0, "double-hung", identifier="win-u")
        door = Door("single", 34.0, 86.0, "left", "inswing", identifier="door-u")

        win_w = WindowPropertiesWidget()
        win_w.canvas = canvas
        win_w.set_window((wall, win, 0.5))

        door_w = DoorPropertiesWidget()
        door_w.canvas = canvas
        door_w.set_door((wall, door, 0.5))

        wall_w = WallPropertiesWidget()
        wall_w.canvas = canvas
        wall_w.set_wall(wall)

        set_unit_system("centimeters")
        win_w.refresh_unit_labels()
        door_w.refresh_unit_labels()
        wall_w.refresh_unit_labels()

        # Unit labels switch to cm
        assert win_w.custom_width_unit_label.get_label() == "cm"
        assert win_w.custom_height_unit_label.get_label() == "cm"
        assert door_w.custom_width_unit_label.get_label() == "cm"
        assert door_w.custom_height_unit_label.get_label() == "cm"
        assert wall_w.custom_thickness_unit_label.get_label() == "cm"
        assert wall_w.custom_height_unit_label.get_label() == "cm"
        assert wall_w.custom_height_end_unit_label.get_label() == "cm"
        assert wall_w.custom_footer_left_unit_label.get_label() == "cm"
        assert wall_w.custom_footer_right_unit_label.get_label() == "cm"
        assert wall_w.custom_footer_depth_unit_label.get_label() == "cm"
        assert wall_w.custom_stud_unit_label.get_label() == "cm"

        # Displayed values convert cleanly (1 in = 2.54 cm)
        assert win_w.custom_width_spin.get_value() == pytest.approx(40.0 * 2.54, abs=0.1)
        assert door_w.custom_height_spin.get_value() == pytest.approx(86.0 * 2.54, abs=0.1)
        assert wall_w.custom_thickness_spin.get_value() == pytest.approx(9.25 * 2.54, abs=0.1)

        # Editing in metric stores accurate canonical inches on model objects
        win_w.custom_width_spin.set_value(127.0)
        assert win.width == pytest.approx(50.0, abs=0.05)

        door_w.custom_height_spin.set_value(203.2)
        assert door.height == pytest.approx(80.0, abs=0.05)

        wall_w.custom_thickness_spin.set_value(25.4)
        assert wall.width == pytest.approx(10.0, abs=0.05)
    finally:
        set_unit_system(prev_unit)
