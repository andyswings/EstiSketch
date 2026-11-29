"""Headless unit tests for AutoSaveManager, rolling backups, and crash recovery."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

from EstiSketch import esk_archive
from EstiSketch.autosave import AutoSaveManager, is_pid_running
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.components import Layer, Level, Room, Wall
from EstiSketch.project_io import open_project


class _MockCanvas(CanvasStateMixin):
    def __init__(self) -> None:
        self.levels = [Level(id="level_0", name="Level 1")]
        self.active_level_id = "level_0"
        self.layers = [Layer(id="layer_0", name="Layer 0", level_id="level_0")]
        self.active_layer_id = "layer_0"
        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.current_wall = None
        self.drawing_wall = False
        self.rooms: list[Room] = []
        self.current_room_points: list[tuple[float, float]] = []
        self.floor_openings: list[object] = []
        self.current_opening_points: list[tuple[float, float]] = []
        self.doors: list[object] = []
        self.windows: list[object] = []
        self.fixtures: list[object] = []
        self.roofs: list[object] = []
        self.roof_lines: list[object] = []
        self.stairs: list[object] = []
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, dict[str, object]] = {}
        self.views_3d: dict[str, object] = {"style": "textured", "sun_hour": 14.0}
        self.blender_sync_state: dict[str, object] = {}
        self.blueprints: list[object] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[list[object]] = []
        self.groups: list[object] = []
        self.selected_items: list[object] = []
        self.existing_ids: list[str] = ["level_0", "layer_0"]
        self.cut_lower_ceiling_under_stairs = False
        self.north_angle = 0.0
        self.ghost_level_id = None
        self.ghost_opacity = 0.25
        self.config = SimpleNamespace(
            UNDO_REDO_LIMIT=50,
            ENABLE_UNDO_REDO_LIMIT=True,
            PIXELS_PER_INCH=2.0,
        )
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []

    def emit(self, _name: str, *_args: object) -> None:
        pass

    def queue_draw(self) -> None:
        pass

    def rebuild_groups_index(self) -> None:
        pass


def test_write_and_recover_autosave_round_trip(tmp_path: Path) -> None:
    autosave_dir = tmp_path / "autosave"
    backups_dir = tmp_path / "backups"

    canvas = _MockCanvas()
    w1 = Wall((0.0, 0.0), (120.0, 0.0), 5.5, 96.0, identifier="wall-1", layer_id="layer_0")
    canvas.wall_sets.append([w1])
    room = Room(
        [(0.0, 0.0), (120.0, 0.0), (120.0, 96.0), (0.0, 96.0)],
        identifier="room-1",
        layer_id="layer_0",
        custom_name="Living Room",
    )
    canvas.rooms.append(room)

    crashed_mgr = AutoSaveManager(
        session_id="999999_deadbeef",
        autosave_dir=autosave_dir,
        backups_dir=backups_dir,
        pid=999999,
    )
    entry = crashed_mgr.write_autosave(
        canvas, 1280, 800, source_filepath="/tmp/sample_house.esk"
    )
    assert entry.snapshot_path.is_file()
    assert entry.metadata_path is not None and entry.metadata_path.is_file()
    assert esk_archive.is_esk_archive(entry.snapshot_path)

    new_mgr = AutoSaveManager(
        session_id="12345_fresh",
        autosave_dir=autosave_dir,
        backups_dir=backups_dir,
    )
    discovered = new_mgr.find_recoverable_sessions()
    assert len(discovered) == 1
    assert discovered[0].session_id == "999999_deadbeef"
    assert discovered[0].project_name == "sample_house.esk"
    assert discovered[0].source_filepath == "/tmp/sample_house.esk"

    restored = _MockCanvas()
    open_project(restored, str(discovered[0].snapshot_path))
    assert len(restored.wall_sets) == 1
    assert len(restored.wall_sets[0]) == 1
    assert restored.wall_sets[0][0].identifier == "wall-1"
    assert len(restored.rooms) == 1
    assert restored.rooms[0].custom_name == "Living Room"
    assert restored.views_3d.get("style") == "textured"

    crashed_mgr.clear_session_autosave()
    assert not entry.snapshot_path.exists()
    assert not entry.metadata_path.exists()


def test_find_recoverable_sessions_filters_live_pid_and_corrupt_files(
    tmp_path: Path,
) -> None:
    autosave_dir = tmp_path / "autosave"
    backups_dir = tmp_path / "backups"
    canvas = _MockCanvas()

    live_pid = os.getpid()
    assert is_pid_running(live_pid) is True
    assert is_pid_running(-1) is False

    # Active sibling session (live PID) should be ignored when ignore_live_pids=True
    live_mgr = AutoSaveManager(
        session_id=f"{live_pid}_sibling",
        autosave_dir=autosave_dir,
        backups_dir=backups_dir,
        pid=live_pid,
    )
    live_mgr.write_autosave(canvas, 800, 600, source_filepath="")

    # Dead PID session #1 (older)
    dead_old = AutoSaveManager(
        session_id="dead_old",
        autosave_dir=autosave_dir,
        backups_dir=backups_dir,
        pid=999991,
    )
    e_old = dead_old.write_autosave(canvas, 800, 600, source_filepath="/tmp/old.esk")
    meta_old = json.loads(e_old.metadata_path.read_text(encoding="utf-8"))
    meta_old["saved_utc"] = "2026-01-01T10:00:00+00:00"
    e_old.metadata_path.write_text(json.dumps(meta_old), encoding="utf-8")

    # Dead PID session #2 (newer)
    dead_new = AutoSaveManager(
        session_id="dead_new",
        autosave_dir=autosave_dir,
        backups_dir=backups_dir,
        pid=999992,
    )
    e_new = dead_new.write_autosave(canvas, 800, 600, source_filepath="/tmp/new.esk")
    meta_new = json.loads(e_new.metadata_path.read_text(encoding="utf-8"))
    meta_new["saved_utc"] = "2026-01-02T10:00:00+00:00"
    e_new.metadata_path.write_text(json.dumps(meta_new), encoding="utf-8")

    # Corrupt snapshot should be safely skipped
    (autosave_dir / "recovery_corrupt.esk").write_bytes(b"not-a-zip")

    # Orphan valid .esk snapshot without .json sidecar should still be discovered
    orphan_path = autosave_dir / "recovery_orphan123.esk"
    esk_archive.save_esk_project(canvas, 800, 600, orphan_path)

    inspector = AutoSaveManager(
        session_id="current_ui",
        autosave_dir=autosave_dir,
        backups_dir=backups_dir,
        pid=999998,
    )
    entries = inspector.find_recoverable_sessions()
    session_ids = [e.session_id for e in entries]

    assert f"{live_pid}_sibling" not in session_ids
    assert "corrupt" not in session_ids
    assert "dead_new" in session_ids
    assert "dead_old" in session_ids
    assert "orphan123" in session_ids
    assert session_ids.index("dead_new") < session_ids.index("dead_old")

    # Discard all removes discovered entries
    inspector.discard_all_recovery_entries(entries)
    assert inspector.find_recoverable_sessions() == []


def test_rolling_backups_create_prune_and_isolate_paths(tmp_path: Path) -> None:
    mgr = AutoSaveManager(
        autosave_dir=tmp_path / "autosave",
        backups_dir=tmp_path / "backups",
    )

    project_a = tmp_path / "folder_a" / "plan.esk"
    project_b = tmp_path / "folder_b" / "plan.esk"
    project_a.parent.mkdir(parents=True)
    project_b.parent.mkdir(parents=True)

    # Non-existent file yields no backup
    assert mgr.create_rolling_backup(project_a, max_backups=3) is None

    # Repeated overwrites create backups and prune to max_backups=3
    created_contents: list[bytes] = []
    for idx in range(5):
        payload = f"version-{idx}".encode("utf-8")
        project_a.write_bytes(payload)
        bkp = mgr.create_rolling_backup(project_a, max_backups=3)
        assert bkp is not None and bkp.is_file()
        assert bkp.read_bytes() == payload
        created_contents.append(payload)

    backups_a = mgr.list_project_backups(project_a)
    assert len(backups_a) == 3
    retained_payloads = {p.read_bytes() for p in backups_a}
    assert retained_payloads == set(created_contents[-3:])

    # Project B with identical filename gets an isolated backup folder
    project_b.write_bytes(b"project-b-v1")
    bkp_b = mgr.create_rolling_backup(project_b, max_backups=3)
    assert bkp_b is not None
    assert mgr.project_backup_dir(project_a) != mgr.project_backup_dir(project_b)
    assert len(mgr.list_project_backups(project_b)) == 1
