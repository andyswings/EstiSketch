"""Headless unit tests for the Settings schema, normalization, and wired preferences."""

from __future__ import annotations

from collections.abc import Iterator
import json
import math
from types import SimpleNamespace

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_draw import CanvasDrawMixin  # noqa: E402
from EstiSketch.Canvas.canvas_state import CanvasStateMixin  # noqa: E402
from EstiSketch.Dialogs.length_input_dialog import NearFootConfirmDialog  # noqa: E402
from EstiSketch.Dialogs.settings_ui import create_settings_dialog  # noqa: E402
from EstiSketch.measurement_utils import (  # noqa: E402
    UNIT_SYSTEMS,
    get_unit_system,
    set_unit_system,
)
from EstiSketch.settings_schema import (  # noqa: E402
    SETTINGS_PAGES,
    all_exposed_setting_keys,
    format_field_choices,
    format_field_label,
    format_field_tooltip,
    iter_setting_fields,
    length_spin_spec,
    normalize_settings,
)
from EstiSketch.snapping_manager import SnappingManager, build_allowed_angles  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_units_fixture() -> Iterator[None]:
    set_unit_system("feet_inches")
    yield
    set_unit_system("feet_inches")


def test_settings_schema_keys_exist_and_dead_keys_excluded() -> None:
    exposed = all_exposed_setting_keys()
    assert len(SETTINGS_PAGES) == 5
    for key in exposed:
        assert key in config.DEFAULT_SETTINGS, f"{key} missing from DEFAULT_SETTINGS"

    removed_dead_keys = {
        "DEFAULT_ROOM_HEIGHT",
        "WALL_DISPLAY_PATTERN",
        "CONSTRUCTION_TYPE",
        "DEFAULT_INTERIOR_WALL_MATERIAL",
        "DEFAULT_EXTERIOR_WALL_MATERIAL",
        "LABOR_COST_PER_HOUR",
        "INCLUDE_COST_ESTIMATE_IN_EXPORT",
    }
    assert exposed.isdisjoint(removed_dead_keys)

    # Newly wired settings must be present in the UI schema
    for expected in (
        "ENABLE_AUTO_SAVE",
        "AUTO_SAVE_INTERVAL",
        "ENABLE_ROLLING_BACKUPS",
        "MAX_BACKUP_COUNT",
        "DEFAULT_FILE_FORMAT",
        "ENABLE_UNDO_REDO_LIMIT",
        "SNAP_TO_ANGLE_INCREMENT",
        "SHOW_MEASUREMENT_HINTS",
        "MAX_RECENT_FILES",
        "ENABLE_PERPENDICULAR_SNAPPING",
        "JOINT_SNAP_TOLERANCE",
    ):
        assert expected in exposed


def test_normalize_settings_upgrades_legacy_format_and_clamps_bounds(
    tmp_path, monkeypatch
) -> None:
    cfg_file = tmp_path / "settings.json"
    cfg_file.write_text(
        json.dumps(
            {
                "DEFAULT_FILE_FORMAT": "json",
                "AUTO_SAVE_INTERVAL": 999,
                "SNAP_TO_ANGLE_INCREMENT": "0",
                "ENABLE_AUTO_SAVE": "false",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "CONFIG_FILE", str(cfg_file))
    loaded = config.load_config()

    assert loaded["DEFAULT_FILE_FORMAT"] == "esk"
    assert loaded["AUTO_SAVE_INTERVAL"] == 60
    assert loaded["SNAP_TO_ANGLE_INCREMENT"] == 1.0
    assert loaded["ENABLE_AUTO_SAVE"] is False

    norm_xml = normalize_settings(
        {"DEFAULT_FILE_FORMAT": "xml"}, config.DEFAULT_SETTINGS
    )
    assert norm_xml["DEFAULT_FILE_FORMAT"] == "xml"


class _DummyStateCanvas(CanvasStateMixin):
    def __init__(self, cfg: SimpleNamespace) -> None:
        self.config = cfg
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []
        self.wall_sets: list[object] = []
        self.walls: list[object] = []
        self.current_wall = None
        self.drawing_wall = False
        self.rooms: list[object] = []
        self.current_room_points: list[object] = []
        self.floor_openings: list[object] = []
        self.current_opening_points: list[object] = []
        self.fixtures: list[object] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[object] = []
        self.doors: list[object] = []
        self.windows: list[object] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.roofs: list[object] = []
        self.stairs: list[object] = []
        self.blueprints: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.groups: list[object] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.north_angle = 0.0


def test_enable_undo_redo_limit_toggles_stack_cap() -> None:
    limited_cfg = SimpleNamespace(ENABLE_UNDO_REDO_LIMIT=True, UNDO_REDO_LIMIT=5)
    limited_canvas = _DummyStateCanvas(limited_cfg)
    for _ in range(12):
        limited_canvas.save_state()
    assert len(limited_canvas.undo_stack) == 5

    unlimited_cfg = SimpleNamespace(ENABLE_UNDO_REDO_LIMIT=False, UNDO_REDO_LIMIT=5)
    unlimited_canvas = _DummyStateCanvas(unlimited_cfg)
    for _ in range(12):
        unlimited_canvas.save_state()
    assert len(unlimited_canvas.undo_stack) == 12


def test_snapping_manager_honors_angle_increment_and_picks_closest() -> None:
    angles_30 = build_allowed_angles(30.0)
    assert angles_30 == [0.0, 30.0, 60.0, 90.0, 120.0, 150.0, 180.0, 210.0, 240.0, 270.0, 300.0, 330.0]

    cfg = SimpleNamespace(
        SNAP_ENABLED=True,
        SNAP_THRESHOLD=4.0,
        SNAP_TO_ANGLE_INCREMENT=30.0,
    )
    mgr = SnappingManager(config=cfg)
    # 29 deg is closest to 30 deg
    rad_29 = math.radians(29.0)
    pt, snap_type = mgr.snap_to_angle(100.0 * math.cos(rad_29), 100.0 * math.sin(rad_29), 0.0, 0.0)
    assert snap_type == "angle"
    snapped_deg = math.degrees(math.atan2(pt[1], pt[0])) % 360.0
    assert math.isclose(snapped_deg, 30.0, abs_tol=1e-6)

    # Update increment dynamically to 5 degrees and verify closest angle (15 deg) wins
    cfg.SNAP_TO_ANGLE_INCREMENT = 5.0
    mgr.sync_from_config()
    rad_14 = math.radians(14.0)
    pt2, snap_type2 = mgr.snap_to_angle(100.0 * math.cos(rad_14), 100.0 * math.sin(rad_14), 0.0, 0.0)
    assert snap_type2 == "angle"
    snapped_deg2 = math.degrees(math.atan2(pt2[1], pt2[0])) % 360.0
    assert math.isclose(snapped_deg2, 15.0, abs_tol=1e-6)


class _DummyDrawCanvas(CanvasDrawMixin):
    def __init__(self, show_rulers: bool, show_hints: bool) -> None:
        self.config = SimpleNamespace(
            PIXELS_PER_INCH=2.0,
            SHOW_RULERS=show_rulers,
            SHOW_MEASUREMENT_HINTS=show_hints,
        )
        self.zoom = 1.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.rulers_drawn = 0
        self.hints_drawn = 0

    def draw_scene(
        self,
        cr: object,
        zoom_transform: float,
        pixels_per_inch: float,
        printing: bool = False,
    ) -> None:
        if getattr(self.config, "SHOW_MEASUREMENT_HINTS", True):
            self.draw_live_measurements(cr, pixels_per_inch)

    def draw_rulers(self, cr: object, width: float, height: float, pixels_per_inch: float) -> None:
        self.rulers_drawn += 1

    def draw_compass_rose(self, cr: object, width: float, height: float) -> None:
        pass

    def draw_live_measurements(self, cr: object, pixels_per_inch: float) -> None:
        self.hints_drawn += 1


def test_show_rulers_and_measurement_hints_toggles() -> None:
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr = cairo.Context(surface)

    canvas_on = _DummyDrawCanvas(show_rulers=True, show_hints=True)
    canvas_on.on_draw(None, cr, 200, 200)
    assert canvas_on.rulers_drawn == 1
    assert canvas_on.hints_drawn == 1

    canvas_off = _DummyDrawCanvas(show_rulers=False, show_hints=False)
    canvas_off.on_draw(None, cr, 200, 200)
    assert canvas_off.rulers_drawn == 0
    assert canvas_off.hints_drawn == 0


def test_length_fields_classification_and_metric_formatting() -> None:
    expected_length_keys = {
        "SNAP_THRESHOLD",
        "WALL_JOIN_TOLERANCE",
        "JOINT_SNAP_TOLERANCE",
        "WALL_LENGTH_SNAP_INCREMENT",
        "WALL_NEAR_FOOT_TOLERANCE",
        "DEFAULT_WALL_HEIGHT",
        "DEFAULT_WALL_WIDTH",
        "DEFAULT_LEVEL_HEIGHT",
        "DEFAULT_DOOR_WIDTH",
        "DEFAULT_DOOR_HEIGHT",
        "DEFAULT_WINDOW_WIDTH",
        "DEFAULT_WINDOW_HEIGHT",
    }
    fields_by_key = {field.key: field for field in iter_setting_fields()}
    actual_length_keys = {key for key, field in fields_by_key.items() if field.is_length}
    assert actual_length_keys == expected_length_keys

    for non_length_key in (
        "PIXELS_PER_INCH",
        "GRID_SPACING",
        "DEFAULT_ZOOM_LEVEL",
        "SNAP_TO_ANGLE_INCREMENT",
    ):
        assert fields_by_key[non_length_key].is_length is False

    for unit_sys in UNIT_SYSTEMS:
        for key in expected_length_keys | {"WALL_NEAR_FOOT_BEHAVIOR"}:
            field = fields_by_key[key]
            label = format_field_label(field, unit_sys)
            tooltip = format_field_tooltip(field, unit_sys)
            choices = format_field_choices(field, unit_sys)
            if unit_sys != "feet_inches":
                assert "inch" not in label.lower(), f"{key} label leaked inches: {label}"
                assert "foot" not in label.lower(), f"{key} label leaked foot: {label}"
                assert "inch" not in tooltip.lower(), f"{key} tooltip leaked inches: {tooltip}"
                assert "foot" not in tooltip.lower(), f"{key} tooltip leaked foot: {tooltip}"
                for _cid, choice_lbl in choices:
                    assert "foot" not in choice_lbl.lower()

        lo_mm, hi_mm, step_mm, digits_mm = length_spin_spec(
            fields_by_key["DEFAULT_WALL_HEIGHT"], unit_sys
        )
        assert hi_mm > lo_mm
        assert step_mm > 0.0
        assert digits_mm >= 0


def _collect_dialog_controls(
    root: Gtk.Widget,
) -> dict[str, tuple[Gtk.Label, Gtk.Widget]]:
    """Map setting labels in ``Gtk.Grid`` rows to ``(label_widget, input_widget)``."""
    found: dict[str, tuple[Gtk.Label, Gtk.Widget]] = {}

    def _walk(node: Gtk.Widget) -> None:
        if isinstance(node, Gtk.Grid):
            row = 0
            while True:
                lbl_w = node.get_child_at(0, row)
                val_w = node.get_child_at(1, row)
                if lbl_w is None or val_w is None:
                    break
                if isinstance(lbl_w, Gtk.Label):
                    found[lbl_w.get_label()] = (lbl_w, val_w)
                row += 1
        child = node.get_first_child()
        while child is not None:
            _walk(child)
            child = child.get_next_sibling()

    _walk(root)
    return found


def test_settings_dialog_opens_in_metric_without_rounding_drift() -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.UNITS = "millimeters"
    cfg.DEFAULT_WALL_HEIGHT = 96.0
    set_unit_system("millimeters")
    canvas = SimpleNamespace()
    dlg = create_settings_dialog(None, cfg, canvas)
    try:
        controls = _collect_dialog_controls(dlg)
        assert "Default wall height (mm)" in controls
        assert "Near-meter tolerance (mm)" in controls
        assert "Near-meter length fix" in controls

        _lbl, wall_spin = controls["Default wall height (mm)"]
        assert isinstance(wall_spin, Gtk.SpinButton)
        assert wall_spin.get_value() == pytest.approx(96.0 * 25.4, abs=1.0)

        _nf_lbl, nf_combo = controls["Near-meter length fix"]
        assert isinstance(nf_combo, Gtk.ComboBoxText)
        assert nf_combo.get_active_text() == "Auto-Snap to Nearest Meter"

        dlg.response(Gtk.ResponseType.OK)
        assert cfg.DEFAULT_WALL_HEIGHT == 96.0
    finally:
        dlg.destroy()


def test_settings_dialog_live_unit_switch_and_edit() -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.UNITS = "feet_inches"
    cfg.DEFAULT_WALL_HEIGHT = 96.0
    canvas = SimpleNamespace()
    dlg = create_settings_dialog(None, cfg, canvas)
    try:
        controls = _collect_dialog_controls(dlg)
        _units_lbl, units_combo = controls["Measurement units"]
        assert isinstance(units_combo, Gtk.ComboBoxText)
        units_combo.set_active_id("millimeters")

        controls = _collect_dialog_controls(dlg)
        assert "Default wall height (mm)" in controls
        _lbl, wall_spin = controls["Default wall height (mm)"]
        assert isinstance(wall_spin, Gtk.SpinButton)
        wall_spin.set_value(2500.0)

        dlg.response(Gtk.ResponseType.OK)
        assert cfg.UNITS == "millimeters"
        assert get_unit_system() == "millimeters"
        assert cfg.DEFAULT_WALL_HEIGHT == pytest.approx(2500.0 / 25.4, rel=1e-4)
    finally:
        dlg.destroy()


def test_settings_dialog_cancel_preserves_units() -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    cfg.UNITS = "feet_inches"
    set_unit_system("feet_inches")
    canvas = SimpleNamespace()
    dlg = create_settings_dialog(None, cfg, canvas)
    try:
        controls = _collect_dialog_controls(dlg)
        _units_lbl, units_combo = controls["Measurement units"]
        assert isinstance(units_combo, Gtk.ComboBoxText)
        units_combo.set_active_id("millimeters")
        dlg.response(Gtk.ResponseType.CANCEL)

        assert cfg.UNITS == "feet_inches"
        assert get_unit_system() == "feet_inches"
    finally:
        dlg.destroy()


def test_near_foot_confirm_dialog_title_respects_unit_system() -> None:
    set_unit_system("feet_inches")
    imp_dlg = NearFootConfirmDialog(None, drawn_str="9' 11.8\"", target_str="10' 0.0\"")
    try:
        assert imp_dlg.get_title() == "Snap Wall to Nearest Foot?"
    finally:
        imp_dlg.destroy()

    set_unit_system("millimeters")
    met_dlg = NearFootConfirmDialog(None, drawn_str="2990 mm", target_str="3000 mm")
    try:
        assert met_dlg.get_title() == "Snap Wall to Nearest Meter?"
    finally:
        met_dlg.destroy()
