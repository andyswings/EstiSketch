"""Headless unit tests for the Settings schema, normalization, and wired preferences."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import cairo

from EstiSketch import config
from EstiSketch.Canvas.canvas_draw import CanvasDrawMixin
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.settings_schema import (
    SETTINGS_PAGES,
    all_exposed_setting_keys,
    normalize_settings,
)
from EstiSketch.snapping_manager import SnappingManager, build_allowed_angles


def test_settings_schema_keys_exist_and_dead_keys_excluded() -> None:
    exposed = all_exposed_setting_keys()
    assert len(SETTINGS_PAGES) == 5
    for key in exposed:
        assert key in config.DEFAULT_SETTINGS, f"{key} missing from DEFAULT_SETTINGS"

    removed_dead_keys = {
        "UNITS",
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

    def draw_scene(self, cr: object, zoom_transform: float, pixels_per_inch: float) -> None:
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
