"""Headless unit tests for EstiSketch automated promo demo replay."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from EstiSketch import demo_replay
from EstiSketch.Canvas.project_reset import reset_canvas_content
from EstiSketch.Canvas.utils import generate_identifier
from EstiSketch.components import (
    Door,
    Fixture,
    Layer,
    Level,
    Room,
    Wall,
    Window,
)
from EstiSketch.main import DEFAULT_DEMO_REPLAY_PATH, parse_cli_args


REPO_ROOT = Path(__file__).resolve().parents[1]
FARMHOUSE_ESK = REPO_ROOT / "qa_test_plans" / "15_t_shaped_farmhouse_porch.esk"
COLONIAL_ESK = REPO_ROOT / "examples" / "demo_houses" / "simple_two_story_colonial.esk"


def test_parse_cli_args_variants() -> None:
    """Verify CLI parsing for bare, space-separated, and ``=`` flag forms."""
    bare = parse_cli_args(["--demo-replay"])
    assert bare.demo_replay_path == DEFAULT_DEMO_REPLAY_PATH
    assert bare.demo_speed == pytest.approx(1.0)
    assert bare.demo_exit_on_finish is False

    custom = parse_cli_args(
        ["--demo-replay", "qa_test_plans/15_t_shaped_farmhouse_porch.esk", "--demo-speed", "2.5"]
    )
    assert custom.demo_replay_path == "qa_test_plans/15_t_shaped_farmhouse_porch.esk"
    assert custom.demo_speed == pytest.approx(2.5)

    eq_form = parse_cli_args(
        ["--demo-replay=custom.esk", "--demo-speed=0.5", "--demo-exit-on-finish"]
    )
    assert eq_form.demo_replay_path == "custom.esk"
    assert eq_form.demo_speed == pytest.approx(0.5)
    assert eq_form.demo_exit_on_finish is True

    bare_before_flag = parse_cli_args(["--demo-replay", "--demo-exit-on-finish"])
    assert bare_before_flag.demo_replay_path == DEFAULT_DEMO_REPLAY_PATH
    assert bare_before_flag.demo_exit_on_finish is True

    plain = parse_cli_args(["--version"])
    assert plain.show_version is True
    assert plain.demo_replay_path is None


def test_load_demo_snapshots_and_choreography_budgets() -> None:
    """Both bundled demo/QA plans load cleanly and budget within target act windows."""
    for esk_path, exp_walls, exp_rooms, exp_roofs in (
        (FARMHOUSE_ESK, 12, 6, 1),
        (COLONIAL_ESK, 24, 9, 2),
    ):
        snap = demo_replay.load_demo_snapshot(esk_path)
        total_walls = sum(len(ws) for ws in snap.wall_sets)
        assert total_walls == exp_walls
        assert len(snap.rooms) == exp_rooms
        assert len(snap.roofs) == exp_roofs

        choreo = demo_replay.build_demo_choreography(snap)
        assert 35.0 <= choreo.act1_duration <= 40.0
        assert 20.0 <= choreo.act2_duration <= 25.0
        assert 8.0 <= choreo.act3_duration <= 10.0

        # Ensure Act 1 starts with exterior walls before interior walls & roof generation.
        kinds = [s.kind for s in choreo.steps if s.act == 1]
        assert "wall_start" in kinds
        assert "place_room" in kinds
        assert "generate_roof" in kinds
        assert kinds.index("wall_start") < kinds.index("place_room") < kinds.index("generate_roof")


def test_order_walls_into_chains_stitches_and_tracks_reversal() -> None:
    """Disconnected/reversed segments stitch into continuous head-to-tail loops."""
    w0 = Wall((0.0, 0.0), (120.0, 0.0), 5.5, 96.0, exterior_wall=True, identifier="w0")
    # Reverse w1 so its end connects to w0.end
    w1 = Wall((120.0, 96.0), (120.0, 0.0), 5.5, 96.0, exterior_wall=True, identifier="w1")
    w2 = Wall((120.0, 96.0), (0.0, 96.0), 5.5, 96.0, exterior_wall=True, identifier="w2")
    w3 = Wall((0.0, 96.0), (0.0, 0.0), 5.5, 96.0, exterior_wall=True, identifier="w3")

    chains = demo_replay.order_walls_into_chains([w2, w0, w3, w1])
    assert len(chains) == 1
    chain = chains[0]
    assert len(chain) == 4
    for idx in range(len(chain) - 1):
        assert chain[idx].end == pytest.approx(chain[idx + 1].start)
    assert chain[-1].end == pytest.approx(chain[0].start)
    rev_flags = {seg.source_wall.identifier: seg.reversed_from_source for seg in chain}
    assert rev_flags["w1"] is True
    assert rev_flags["w0"] is False


class _HeadlessCanvasStub:
    """Minimal headless canvas supporting Act 1 step execution without GTK/Cairo."""

    def __init__(self) -> None:
        self.config = SimpleNamespace(
            PIXELS_PER_INCH=2.0,
            WINDOW_WIDTH=1200,
            WINDOW_HEIGHT=800,
            DEFAULT_WALL_WIDTH=5.5,
            DEFAULT_WALL_HEIGHT=96.0,
            WALL_NEAR_FOOT_BEHAVIOR="prompt",
            WALL_AUTO_SNAP_NEAR_FOOT=True,
            WALL_QUANTIZE_INCH=0.25,
        )
        self.Wall = Wall
        self.Room = Room
        self.FloorOpening = object
        self.Fixture = Fixture
        self.Text = object
        self.Dimension = object
        self.DimensionChain = object
        self.LeaderCallout = object
        self.Circle = object
        self.Arc = object

        self.zoom = 1.0
        self.offset_x = 80.0
        self.offset_y = 80.0
        self.existing_ids: list[str] = []
        self.levels: list[Level] = [Level(id="level_0", name="Level 1", elevation=0.0)]
        self.layers: list[Layer] = [
            Layer(id="layer_0", name="Layer 0", visible=True, locked=False, level_id="level_0")
        ]
        self.active_level_id = "level_0"
        self.active_layer_id = "layer_0"
        self.show_all_levels = False
        self.ghost_level_id: str | None = None
        self.cut_lower_ceiling_under_stairs = False
        self.north_angle = 0.0
        self.tool_mode: str | None = "pointer"
        self.snap_type = "none"
        self.alignment_candidate = None
        self.raw_current_end = None

        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.current_wall: Wall | None = None
        self.drawing_wall = False
        self.rooms: list[Room] = []
        self.current_room_points: list[tuple[float, float]] = []
        self.floor_openings: list[object] = []
        self.fixtures: list[Fixture] = []
        self.doors: list[tuple[Wall, Door, float]] = []
        self.windows: list[tuple[Wall, Window, float]] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.polyline_sets: list[list[object]] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.stairs: list[object] = []
        self.roofs: list[object] = []
        self.groups: list[object] = []
        self.custom_assets: list[object] = []
        self.blueprints: list[object] = []
        self.selected_items: list[dict[str, object]] = []
        self.clipboard: list[object] = []
        self.undo_stack: list[object] = []
        self.redo_stack: list[object] = []
        self._roof_edge_markings: dict[str, str] = {}
        self.active_fixture_type = "base_cabinet"
        self.active_fixture_rotation = 0.0
        self.events_emitted: list[str] = []

    def generate_identifier(self, prefix: str, existing: list[str]) -> str:
        return generate_identifier(prefix, existing)

    def get_width(self) -> int:
        return 1200

    def get_height(self) -> int:
        return 800

    def model_to_device(self, x: float, y: float, ppi: float) -> tuple[float, float]:
        t = self.zoom * ppi
        return (x * t + self.offset_x, y * t + self.offset_y)

    def device_to_model(self, dx: float, dy: float, ppi: float) -> tuple[float, float]:
        t = self.zoom * ppi
        return ((dx - self.offset_x) / t, (dy - self.offset_y) / t)

    def set_active_level(self, level_id: str) -> None:
        self.active_level_id = level_id

    def set_ghost_level(self, gid: str | None) -> None:
        self.ghost_level_id = gid

    def get_walls_marked_for_roof(self) -> dict[str, str]:
        return self._roof_edge_markings

    def clear_roof_markings(self) -> None:
        self._roof_edge_markings.clear()

    def on_motion(self, _ctrl: object, _x: float, _y: float) -> None:
        pass

    def on_click(self, _ctrl: object, n_press: int, x: float, y: float) -> None:
        mx, my = self.device_to_model(x, y, 2.0)
        if self.tool_mode == "draw_walls":
            if n_press == 1:
                if not self.drawing_wall:
                    self.drawing_wall = True
                    wid = self.generate_identifier("wall", self.existing_ids)
                    self.current_wall = Wall((mx, my), (mx, my), 5.5, 96.0, identifier=wid)
                else:
                    assert self.current_wall is not None
                    wid = self.generate_identifier("wall", self.existing_ids)
                    self.existing_ids.append(wid)
                    w = Wall(self.current_wall.start, (mx, my), 5.5, 96.0, identifier=wid)
                    self.walls.append(w)
                    self.current_wall.start = (mx, my)
            elif n_press == 2:
                self.wall_sets.append(self.walls.copy())
                self.walls = []
                self.current_wall = None
                self.drawing_wall = False
        elif self.tool_mode == "draw_rooms":
            if n_press == 1:
                self.current_room_points.append((mx, my))
            elif n_press == 2:
                self.finalize_room()
        elif self.tool_mode == "add_fixture" and n_press == 1:
            fid = self.generate_identifier("fixture", self.existing_ids)
            self.existing_ids.append(fid)
            self.fixtures.append(
                Fixture(symbol_type=self.active_fixture_type, x=mx, y=my, identifier=fid)
            )

    def finalize_room(self) -> None:
        if len(self.current_room_points) >= 3:
            rid = self.generate_identifier("room", self.existing_ids)
            self.existing_ids.append(rid)
            self.rooms.append(
                Room(list(self.current_room_points), identifier=rid, layer_id=self.active_layer_id)
            )
        self.current_room_points = []

    def generate_roof_from_marked_walls(
        self,
        pitch_rise: int = 6,
        pitch_run: int = 12,
        overhang: float = 12.0,
        material: str = "asphalt_shingle",
    ) -> object:
        return None

    def solve_active_roof(self, _roof: object) -> None:
        pass

    def save_state(self) -> None:
        pass

    def emit(self, name: str, *_args: object) -> None:
        self.events_emitted.append(name)

    def queue_draw(self) -> None:
        pass

    def update_hint(self, _msg: str) -> None:
        pass


class _HeadlessAppStub:
    def __init__(self, canvas: _HeadlessCanvasStub) -> None:
        self.canvas = canvas
        self.viewport_3d = SimpleNamespace(
            is_ready_for_camera=lambda: True,
            sync_from_canvas=lambda: None,
            demo_reset_camera_preset=lambda _p="iso": True,
            demo_set_render_style=lambda _s="textured": None,
            demo_set_auto_hide_roofs=lambda _v: None,
            demo_set_time_of_day=lambda _h: None,
            demo_step_camera=lambda **_kw: True,
            demo_set_dollhouse_level=lambda _l: None,
            demo_set_roofs_visible=lambda _v: None,
            demo_set_hud_message=lambda _m: None,
        )
        self.current_filepath: str | None = None
        self._project_display_name: str | None = None
        self.properties_dock = None

    def clear_canvas_and_reset(self) -> None:
        reset_canvas_content(self.canvas)

    def _update_window_title(self) -> None:
        pass

    def select_tool_for_demo(self, tool_name: str) -> None:
        self.canvas.tool_mode = tool_name

    def quit(self) -> None:
        pass


def test_headless_act1_execution_reconstructs_farmhouse_plan() -> None:
    """Running Act 1 headlessly constructs walls, openings, rooms, fixtures, and roof."""
    canvas = _HeadlessCanvasStub()
    app = _HeadlessAppStub(canvas)
    ctrl = demo_replay.DemoReplayController(app, FARMHOUSE_ESK, speed=1.0)
    ctrl._prepare_workspace()

    assert canvas.config.WALL_NEAR_FOOT_BEHAVIOR == "auto"

    for step in ctrl.choreography.steps:
        if step.act != 1:
            continue
        ctrl._begin_step(step)
        ctrl._update_step(step, 0.5, 0.016)
        ctrl._update_step(step, 1.0, 0.016)
        ctrl._end_step(step)

    assert sum(len(ws) for ws in canvas.wall_sets) == 12
    assert len(canvas.doors) == 5
    assert len(canvas.windows) == 3
    assert len(canvas.rooms) == 6
    assert len(canvas.fixtures) == 21
    assert len(canvas.roofs) == 1
    assert len(canvas.dimension_chains) == 1
    assert len(canvas.leader_callouts) == 1

    ctrl._cleanup_ui_hooks()
    assert canvas.config.WALL_NEAR_FOOT_BEHAVIOR == "prompt"


def test_playback_controls_and_timestamp_report() -> None:
    """Verify pause/resume, speed ladder clamping, and timestamp report formatting."""
    canvas = _HeadlessCanvasStub()
    app = _HeadlessAppStub(canvas)
    ctrl = demo_replay.DemoReplayController(app, FARMHOUSE_ESK, speed=1.0)

    assert ctrl.paused is False
    assert ctrl.toggle_pause() is True
    assert ctrl.toggle_pause() is False

    assert ctrl.adjust_speed(+1) == pytest.approx(1.25)
    assert ctrl.adjust_speed(-1) == pytest.approx(1.0)
    for _ in range(15):
        ctrl.adjust_speed(+1)
    assert ctrl.speed == pytest.approx(4.0)
    for _ in range(15):
        ctrl.adjust_speed(-1)
    assert ctrl.speed == pytest.approx(0.25)

    records = [
        demo_replay.ActTimingRecord(1, "2D Drafting", 0.0, 37.0),
        demo_replay.ActTimingRecord(2, "3D Exploration", 37.0, 59.0),
        demo_replay.ActTimingRecord(3, ".glb Export & Outro", 59.0, 67.5),
    ]
    report = demo_replay.format_timestamp_report(records)
    assert "Act 1: 37.00s" in report
    assert "Act 2: 22.00s" in report
    assert "Act 3:  8.50s" in report
    assert "01:07.5" in report


def test_compass_and_demo_overlay_do_not_connect_stray_line() -> None:
    """Compass rose and demo cursor rings must clear Cairo paths before arc() calls."""
    import cairo

    from EstiSketch.Canvas.compass import draw_north_arrow

    surface = cairo.ImageSurface(cairo.Format.ARGB32, 1000, 600)
    cr = cairo.Context(surface)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.paint()

    # Draw compass rose in top-right; it must not leave an active current point.
    draw_north_arrow(cr, 952.0, 64.0, 28.0, 0.0, show_degree_label=True)
    assert cr.has_current_point() is False

    # Even if a caller leaves an active current point at (950, 60), the overlay
    # must clear it before drawing click/snap arcs around (300, 300).
    canvas = _HeadlessCanvasStub()
    app = _HeadlessAppStub(canvas)
    ctrl = demo_replay.DemoReplayController(app, FARMHOUSE_ESK, speed=1.0)
    ctrl._cursor_visible = True
    ctrl._cursor_model = canvas.device_to_model(300.0, 300.0, 2.0)
    ctrl._click_pulse_age = 0.05
    canvas.snap_type = "endpoint"

    cr.move_to(950.0, 60.0)
    ctrl._draw_canvas_overlay(cr, 1000, 600)
    surface.flush()

    # Midpoint between (950, 60) and (300, 300) is (625, 180) — far outside
    # both compass and cursor, so it must stay pure white (0xFF, 0xFF, 0xFF).
    stride = surface.get_stride()
    data = surface.get_data()
    off = 180 * stride + 625 * 4
    b, g, r = data[off], data[off + 1], data[off + 2]
    assert (r, g, b) == (255, 255, 255)
