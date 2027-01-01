"""Regression tests for Stage 5 trim, moldings, and wall tile / backsplash layouts."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from EstiSketch import config, native_3d  # noqa: E402
from EstiSketch.View3D.editor import (  # noqa: E402
    Editor3DController,
    _room_wall_interior_side,
)
from EstiSketch.components import Door, Layer, Level, Room, Wall, Window  # noqa: E402
from EstiSketch.geometry.moldings import (  # noqa: E402
    BASEBOARD_PROFILES,
    CASING_PROFILES,
    CHAIR_RAIL_PROFILES,
    CROWN_PROFILES,
    WALL_TILE_PATTERNS,
    WALL_TILE_ZONES,
    find_walls_bordering_room,
    normalize_baseboard_profile,
    normalize_casing_profile,
    normalize_chair_rail_profile,
    normalize_crown_profile,
    normalize_wall_tile_pattern,
    normalize_wall_tile_zone,
)
from EstiSketch.native_3d import PickHit  # noqa: E402
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.scene_ir.builder import build_scene_ir  # noqa: E402
from EstiSketch.scene_ir.parsed import parse_estisketch_canvas  # noqa: E402


def _make_canvas() -> object:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch.Canvas import canvas_area

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return canvas_area.create_canvas_area(cfg)


def _make_stub_canvas(
    *,
    walls: list[Wall] | None = None,
    rooms: list[Room] | None = None,
    doors: list[tuple[Wall, Door, float]] | None = None,
    windows: list[tuple[Wall, Window, float]] | None = None,
    layers: list[Layer] | None = None,
    levels: list[Level] | None = None,
) -> SimpleNamespace:
    wall_list = walls or []
    layer_list = layers or [Layer(id="layer_0", name="Floor 1", level_id="level_0")]
    level_list = levels or [Level(id="level_0", name="Floor 1", elevation=0.0)]
    events: list[str] = []
    locked_layers = {ly.id for ly in layer_list if ly.locked}
    return SimpleNamespace(
        wall_sets=[wall_list] if wall_list else [],
        rooms=rooms or [],
        doors=doors or [],
        windows=windows or [],
        roofs=[],
        stairs=[],
        fixtures=[],
        columns=[],
        beams=[],
        railings=[],
        layers=layer_list,
        levels=level_list,
        selected_items=[],
        active_layer_id=layer_list[0].id,
        events=events,
        is_object_on_locked_layer=lambda obj: getattr(obj, "layer_id", "") in locked_layers,
        save_state=lambda: events.append("save_state"),
        queue_draw=lambda: events.append("queue_draw"),
        emit=lambda sig, *_args: events.append(sig),
    )


def test_molding_and_wall_tile_normalizers() -> None:
    assert len(WALL_TILE_PATTERNS) == 9
    assert len(WALL_TILE_ZONES) == 3
    for pid, _ in BASEBOARD_PROFILES:
        assert normalize_baseboard_profile(pid.upper()) == pid
    assert normalize_baseboard_profile("unknown") == "colonial"
    for cid, _ in CROWN_PROFILES:
        assert normalize_crown_profile(cid) == cid
    assert normalize_crown_profile("bogus") == "none"
    for rid, _ in CHAIR_RAIL_PROFILES:
        assert normalize_chair_rail_profile(rid) == rid
    assert normalize_chair_rail_profile("bogus") == "none"
    for cid, _ in CASING_PROFILES:
        assert normalize_casing_profile(cid) == cid
    assert normalize_casing_profile("bogus") == "standard"
    for tid, _ in WALL_TILE_PATTERNS:
        assert normalize_wall_tile_pattern(tid) == tid
    assert normalize_wall_tile_pattern("bogus") == "none"
    for zid, _ in WALL_TILE_ZONES:
        assert normalize_wall_tile_zone(zid) == zid
    assert normalize_wall_tile_zone("bogus") == "full"


def test_find_walls_bordering_room_matches_editor_interior_side() -> None:
    # Rectangular room clockwise in 2D Y-down inches: interior is on each wall's "left" side.
    rect = Room(
        points=[(0.0, 0.0), (120.0, 0.0), (120.0, 100.0), (0.0, 100.0)],
        identifier="r_rect",
    )
    rect.name = "Kitchen"
    w_n = Wall((0.0, 0.0), (120.0, 0.0), width=5.5, height=96.0, identifier="w_n")
    w_e = Wall((120.0, 0.0), (120.0, 100.0), width=5.5, height=96.0, identifier="w_e")
    w_s = Wall((0.0, 100.0), (120.0, 100.0), width=5.5, height=96.0, identifier="w_s")  # reversed
    w_w = Wall((0.0, 100.0), (0.0, 0.0), width=5.5, height=96.0, identifier="w_w")
    w_far = Wall((300.0, 300.0), (420.0, 300.0), width=5.5, height=96.0, identifier="w_far")

    matched = dict(find_walls_bordering_room(rect, [[w_n, w_e, w_s, w_w, w_far]]))
    assert set(matched.keys()) == {w_n, w_e, w_s, w_w}
    for wall, side in matched.items():
        assert side == _room_wall_interior_side(wall, rect)
    assert matched[w_n] == "left"
    assert matched[w_s] == "right"

    # Non-convex L-shaped room: inner notch wall must still pick the true interior face.
    l_room = Room(
        points=[
            (0.0, 0.0),
            (200.0, 0.0),
            (200.0, 100.0),
            (100.0, 100.0),
            (100.0, 200.0),
            (0.0, 200.0),
        ],
        identifier="r_l",
    )
    l_room.name = "Living L"
    w_notch_h = Wall((100.0, 100.0), (200.0, 100.0), width=5.5, height=96.0, identifier="w_nh")
    w_notch_v = Wall((100.0, 100.0), (100.0, 200.0), width=5.5, height=96.0, identifier="w_nv")
    matched_l = dict(find_walls_bordering_room(l_room, [[w_notch_h, w_notch_v]]))
    assert matched_l[w_notch_h] == _room_wall_interior_side(w_notch_h, l_room) == "right"
    assert matched_l[w_notch_v] == _room_wall_interior_side(w_notch_v, l_room) == "left"


def test_xml_roundtrip_and_legacy_defaults() -> None:
    c = _make_canvas()
    w = Wall(
        (0.0, 0.0),
        (144.0, 0.0),
        width=5.5,
        height=96.0,
        identifier="w_mold_xml",
        layer_id=c.active_layer_id,
    )
    w.left_baseboard = True
    w.right_baseboard = False
    w.baseboard_profile = "victorian"
    w.left_crown = "colonial"
    w.right_crown = "cove"
    w.left_chair_rail = "wainscot_cap"
    w.right_chair_rail = "traditional"
    w.trim_color = (0.95, 0.93, 0.88)
    w.left_tile_pattern = "herringbone"
    w.right_tile_pattern = "subway"
    w.left_tile_zone = "full"
    w.right_tile_zone = "backsplash"
    w.left_tile_scale = 1.5
    w.right_tile_scale = 0.75
    w.left_tile_color = (0.8, 0.85, 0.9)
    w.right_tile_color = (0.92, 0.9, 0.86)
    c.wall_sets = [[w]]

    d = Door("single", 36.0, 80.0, "left", "inswing", identifier="d_xml")
    d.casing_profile = "craftsman"
    d.casing_color = (0.2, 0.25, 0.3)
    c.doors = [(w, d, 0.3)]

    win = Window(36.0, 48.0, "double-hung", identifier="win_xml")
    win.casing_profile = "colonial"
    win.casing_color = (0.9, 0.88, 0.84)
    c.windows = [(w, win, 0.7)]

    with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as tf:
        path = tf.name
    try:
        save_project(c, 800, 600, path)
        c2 = _make_canvas()
        open_project(c2, path)
        lw = c2.wall_sets[0][0]
        assert lw.baseboard_profile == "victorian"
        assert lw.left_crown == "colonial"
        assert lw.right_crown == "cove"
        assert lw.left_chair_rail == "wainscot_cap"
        assert lw.right_chair_rail == "traditional"
        assert lw.trim_color == pytest.approx((0.95, 0.93, 0.88), abs=0.01)
        assert lw.left_tile_pattern == "herringbone"
        assert lw.right_tile_pattern == "subway"
        assert lw.left_tile_zone == "full"
        assert lw.right_tile_zone == "backsplash"
        assert lw.left_tile_scale == pytest.approx(1.5, abs=0.01)
        assert lw.right_tile_scale == pytest.approx(0.75, abs=0.01)
        assert lw.left_tile_color == pytest.approx((0.8, 0.85, 0.9), abs=0.01)
        assert lw.right_tile_color == pytest.approx((0.92, 0.9, 0.86), abs=0.01)

        ld = c2.doors[0][1]
        assert ld.casing_profile == "craftsman"
        assert ld.casing_color == pytest.approx((0.2, 0.25, 0.3), abs=0.01)

        lwin = c2.windows[0][1]
        assert lwin.casing_profile == "colonial"
        assert lwin.casing_color == pytest.approx((0.9, 0.88, 0.84), abs=0.01)
    finally:
        if os.path.exists(path):
            os.remove(path)

    with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False) as tf:
        tf.write(
            '<Project window_width="800" window_height="600"><Levels/><Layers/>'
            '<WallSets><WallSet><Wall identifier="w_old">'
            '<Start x="0" y="0"/><End x="120" y="0"/><Width>5.5</Width><Height>96</Height>'
            '</Wall></WallSet></WallSets>'
            '<Doors><Door wall_identifier="w_old" ratio="0.5" width="32" height="80" '
            'identifier="d_old"/></Doors>'
            '<Windows><Window wall_identifier="w_old" ratio="0.2" width="30" height="48" '
            'identifier="win_old"/></Windows>'
            '</Project>'
        )
        legacy_path = tf.name
    try:
        c3 = _make_canvas()
        open_project(c3, legacy_path)
        ow = c3.wall_sets[0][0]
        assert ow.baseboard_profile == "colonial"
        assert ow.left_crown == "none"
        assert ow.right_crown == "none"
        assert ow.left_chair_rail == "none"
        assert ow.right_chair_rail == "none"
        assert ow.trim_color is None
        assert ow.left_tile_pattern == "none"
        assert ow.right_tile_pattern == "none"
        assert ow.left_tile_zone == "full"
        assert ow.right_tile_zone == "full"
        assert c3.doors[0][1].casing_profile == "standard"
        assert c3.doors[0][1].casing_color is None
        assert c3.windows[0][1].casing_profile == "standard"
        assert c3.windows[0][1].casing_color is None
    finally:
        if os.path.exists(legacy_path):
            os.remove(legacy_path)


def test_native_3d_moldings_wall_tile_and_casing_meshes(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip("Native 3D extension unavailable")

    def _stats_for(wall: Wall, doors: list[tuple[Wall, Door, float]] | None = None) -> tuple[int, str]:
        stub = _make_stub_canvas(walls=[wall], doors=doors or [])
        scene = build_scene_ir(parse_estisketch_canvas(stub))
        session = native_3d.create_native_session()
        session.load_scene(scene.to_json())
        stats = json.loads(session.mesh_stats_json())
        obj_path = tmp_path / "scene.obj"
        session.export_obj(str(obj_path))
        return int(stats["triangle_count"]), obj_path.read_text(encoding="utf-8")

    plain_w = Wall((0.0, 0.0), (144.0, 0.0), width=5.5, height=96.0, identifier="w_plain")
    plain_tris, plain_obj = _stats_for(plain_w)

    trim_w = Wall((0.0, 0.0), (144.0, 0.0), width=5.5, height=96.0, identifier="w_trim")
    trim_w.left_baseboard = True
    trim_w.baseboard_profile = "victorian"
    trim_w.left_crown = "colonial"
    trim_w.left_chair_rail = "traditional"
    trim_tris, trim_obj = _stats_for(trim_w)
    assert trim_tris > plain_tris
    assert "Baseboard" in trim_obj

    bs_w = Wall((0.0, 0.0), (144.0, 0.0), width=5.5, height=96.0, identifier="w_bs")
    bs_w.left_tile_pattern = "subway"
    bs_w.left_tile_zone = "backsplash"
    bs_w.right_tile_pattern = "hex"
    bs_w.right_tile_zone = "wainscot"
    bs_tris, bs_obj = _stats_for(bs_w)
    assert bs_tris > plain_tris
    assert "LeftBacksplash" in bs_obj
    assert "RightBacksplash" in bs_obj

    full_w = Wall((0.0, 0.0), (144.0, 0.0), width=5.5, height=96.0, identifier="w_full")
    full_w.left_tile_pattern = "hex"
    full_w.left_tile_zone = "full"
    full_tris, full_obj = _stats_for(full_w)
    assert full_tris == plain_tris
    assert "LeftBacksplash" not in full_obj

    casing_tris: list[int] = []
    for profile in ("none", "standard", "craftsman"):
        w = Wall((0.0, 0.0), (144.0, 0.0), width=5.5, height=96.0, identifier="w_door")
        door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d_casing")
        door.casing_profile = profile
        tris, _ = _stats_for(w, doors=[(w, door, 0.5)])
        casing_tris.append(tris)
    assert casing_tris[0] < casing_tris[1] < casing_tris[2]


def test_properties_dock_moldings_wall_tile_and_room_apply() -> None:
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "4.0")
    from EstiSketch.Dialogs.properties_dock import (
        DoorPropertiesWidget,
        RoomPropertiesWidget,
        WallPropertiesWidget,
        WindowPropertiesWidget,
    )

    lvl0 = Level(id="level_0", name="Floor 1", elevation=0.0)
    lvl1 = Level(id="level_1", name="Floor 2", elevation=108.0)
    ly0 = Layer(id="layer_0", name="F1", level_id="level_0", locked=False)
    ly_locked = Layer(id="layer_lock", name="F1 Locked", level_id="level_0", locked=True)
    ly1 = Layer(id="layer_1", name="F2", level_id="level_1", locked=False)

    w_open = Wall((0.0, 0.0), (120.0, 0.0), width=5.5, height=96.0, identifier="w_open", layer_id="layer_0")
    w_locked_obj = Wall((120.0, 0.0), (120.0, 100.0), width=5.5, height=96.0, identifier="w_lo", layer_id="layer_0")
    w_locked_obj.locked = True
    w_locked_layer = Wall((0.0, 100.0), (120.0, 100.0), width=5.5, height=96.0, identifier="w_ll", layer_id="layer_lock")
    w_other_lvl = Wall((0.0, 100.0), (0.0, 0.0), width=5.5, height=96.0, identifier="w_ol", layer_id="layer_1")
    room = Room(
        points=[(0.0, 0.0), (120.0, 0.0), (120.0, 100.0), (0.0, 100.0)],
        identifier="r_dining",
        layer_id="layer_0",
    )
    room.name = "Dining"
    stub = _make_stub_canvas(
        walls=[w_open, w_locked_obj, w_locked_layer, w_other_lvl],
        rooms=[room],
        layers=[ly0, ly_locked, ly1],
        levels=[lvl0, lvl1],
    )

    wall_ui = WallPropertiesWidget()
    wall_ui.canvas = stub
    wall_ui.set_wall(w_open)
    wall_ui.left_tile_pattern_combo.set_active_id("herringbone")
    wall_ui.left_tile_zone_combo.set_active_id("backsplash")
    wall_ui.baseboard_profile_combo.set_active_id("craftsman")
    wall_ui.left_crown_combo.set_active_id("cove")
    wall_ui.right_chair_rail_combo.set_active_id("wainscot_cap")
    assert w_open.left_tile_pattern == "herringbone"
    assert w_open.left_tile_zone == "backsplash"
    assert wall_ui.left_tile_zone_combo.get_sensitive() is True
    assert wall_ui.right_tile_zone_combo.get_sensitive() is False
    assert w_open.baseboard_profile == "craftsman"
    assert w_open.left_crown == "cove"
    assert w_open.right_chair_rail == "wainscot_cap"

    w_open.left_tile_scale = 1.25
    w_open.right_tile_scale = 0.8
    w_open.left_tile_color = (0.1, 0.2, 0.3)
    w_open.right_tile_color = (0.4, 0.5, 0.6)
    wall_ui.on_swap_wall_sides(None)
    assert w_open.right_tile_pattern == "herringbone"
    assert w_open.right_tile_zone == "backsplash"
    assert w_open.right_tile_scale == pytest.approx(1.25)
    assert w_open.left_tile_scale == pytest.approx(0.8)
    assert w_open.right_tile_color == (0.1, 0.2, 0.3)
    assert w_open.left_tile_color == (0.4, 0.5, 0.6)
    assert w_open.right_crown == "cove"
    assert w_open.left_chair_rail == "wainscot_cap"

    room_ui = RoomPropertiesWidget()
    room_ui.canvas = stub
    room_ui.set_room(room)
    room_ui.room_baseboard_check.set_active(True)
    room_ui.room_baseboard_profile_combo.set_active_id("victorian")
    room_ui.room_crown_combo.set_active_id("colonial")
    room_ui.room_chair_rail_combo.set_active_id("traditional")
    stub.events.clear()
    room_ui.on_apply_room_moldings_clicked(room_ui.apply_room_moldings_btn)
    assert "save_state" in stub.events
    assert w_open.baseboard_profile == "victorian"
    assert w_open.left_baseboard is True
    assert w_open.left_crown == "colonial"
    assert w_open.left_chair_rail == "traditional"
    assert w_locked_obj.left_crown == "none"
    assert w_locked_layer.left_crown == "none"
    assert w_other_lvl.left_crown == "none"

    door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d_ui")
    door_ui = DoorPropertiesWidget()
    door_ui.canvas = stub
    door_ui.set_door((w_open, door, 0.5))
    door_ui.casing_profile_combo.set_active_id("colonial")
    assert door.casing_profile == "colonial"

    win = Window(36.0, 48.0, "double-hung", identifier="win_ui")
    win_ui = WindowPropertiesWidget()
    win_ui.canvas = stub
    win_ui.set_window((w_open, win, 0.5))
    win_ui.casing_profile_combo.set_active_id("modern")
    assert win.casing_profile == "modern"


def test_3d_paint_brush_wall_tile_moldings_and_casing() -> None:
    room = Room(
        points=[(0.0, 0.0), (120.0, 0.0), (120.0, 100.0), (0.0, 100.0)],
        identifier="r_bath",
        layer_id="layer_0",
    )
    room.name = "Bath"
    w1 = Wall((0.0, 0.0), (120.0, 0.0), width=5.5, height=96.0, identifier="w1", layer_id="layer_0")
    w2 = Wall((120.0, 0.0), (120.0, 100.0), width=5.5, height=96.0, identifier="w2", layer_id="layer_0")
    door = Door("single", 36.0, 80.0, "left", "inswing", identifier="d1")
    win = Window(36.0, 48.0, "double-hung", identifier="win1")
    stub = _make_stub_canvas(
        walls=[w1, w2],
        rooms=[room],
        doors=[(w1, door, 0.3)],
        windows=[(w1, win, 0.7)],
    )

    ctrl = Editor3DController()
    ctrl.brush.wall_finish = "Tile"
    ctrl.brush.wall_color = "#FFFFFF"
    ctrl.brush.wall_tile_pattern = "subway"
    ctrl.brush.wall_tile_zone = "backsplash"
    ctrl.brush.baseboard_profile = "victorian"
    ctrl.brush.crown_molding = "colonial"
    ctrl.brush.chair_rail = "traditional"
    ctrl.brush.casing_profile = "craftsman"

    # Paint wall backsplash face (single)
    hit_bs = PickHit(
        entity_id="w1",
        entity_kind="wall",
        sub_part="LeftBacksplash",
        world_pos_m=(0.0, 0.0, 1.0),
        normal=(0.0, -1.0, 0.0),
        distance_m=2.0,
    )
    res = ctrl._apply_paint(stub, hit_bs)
    assert res.mutated is True
    assert w1.left_tile_pattern == "subway"
    assert w1.left_tile_zone == "backsplash"

    # Shift+Click baseboard applies moldings room-wide
    hit_bb = PickHit(
        entity_id="w1",
        entity_kind="wall",
        sub_part="Baseboard",
        world_pos_m=(0.0, 0.0, 0.05),
        normal=(0.0, -1.0, 0.0),
        distance_m=2.0,
    )
    res_bb = ctrl._apply_paint(stub, hit_bb, room_wide=True)
    assert res_bb.mutated is True
    assert w1.baseboard_profile == "victorian"
    assert w1.left_crown == "colonial"
    assert w2.left_crown == "colonial"
    assert w2.left_chair_rail == "traditional"

    # Paint door & window casing profiles
    hit_door = PickHit(
        entity_id="d1",
        entity_kind="opening",
        sub_part="Frame",
        world_pos_m=(0.0, 0.0, 1.0),
        normal=(0.0, -1.0, 0.0),
        distance_m=2.0,
    )
    res_d = ctrl._apply_paint(stub, hit_door)
    assert res_d.mutated is True
    assert door.casing_profile == "craftsman"

    hit_win = PickHit(
        entity_id="win1",
        entity_kind="opening",
        sub_part="Frame",
        world_pos_m=(0.0, 0.0, 1.5),
        normal=(0.0, -1.0, 0.0),
        distance_m=2.0,
    )
    ctrl.brush.casing_profile = "modern"
    res_win = ctrl._apply_paint(stub, hit_win)
    assert res_win.mutated is True
    assert win.casing_profile == "modern"

    # Eyedropper samples back wall tile/moldings and opening casing
    ctrl.brush.wall_tile_pattern = "none"
    ctrl.brush.baseboard_profile = "colonial"
    ctrl.brush.crown_molding = "none"
    ctrl.brush.casing_profile = "standard"

    samp_w = ctrl._sample_eyedropper(stub, hit_bs)
    assert samp_w.brush_sampled is True
    assert ctrl.brush.wall_tile_pattern == "subway"
    assert ctrl.brush.wall_tile_zone == "backsplash"
    assert ctrl.brush.baseboard_profile == "victorian"
    assert ctrl.brush.crown_molding == "colonial"

    samp_d = ctrl._sample_eyedropper(stub, hit_door)
    assert samp_d.brush_sampled is True
    assert ctrl.brush.casing_profile == "craftsman"
