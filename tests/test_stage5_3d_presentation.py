"""Tests for Stage 5 3D Presentation & Views: ceilings, OBJ export, section cuts, bookmarks."""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, file_menu, native_3d  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Dialogs.properties_dock import RoomPropertiesWidget  # noqa: E402
from EstiSketch.View3D import Viewport3DWidget  # noqa: E402
from EstiSketch.View3D.camera_bookmarks import (  # noqa: E402
    delete_builtin_camera_bookmark,
    list_builtin_camera_bookmarks,
    normalize_saved_views,
    save_builtin_camera_bookmark,
)
from EstiSketch.View3D.editor import Editor3DController  # noqa: E402
from EstiSketch.View3D.section_cut import (  # noqa: E402
    SectionCutState,
    bounds_offset_range,
    ray_drag_offset_m,
    section_plane_quad_and_handle,
)
from EstiSketch.components import Room  # noqa: E402
from EstiSketch.esk_archive import open_esk_project, save_esk_project  # noqa: E402
from EstiSketch.geometry.ceilings import (  # noqa: E402
    CEILING_PATTERNS,
    normalize_ceiling_pattern,
)
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.scene_ir import build_scene_ir_from_canvas  # noqa: E402
from EstiSketch.ui.command_registry import build_command_catalog  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SIMPLE_HOUSE_XML = REPO_ROOT / "tests" / "fixtures" / "simple_house.xml"


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _menu_actions(menu: object) -> set[str]:
    found: set[str] = set()
    for i in range(menu.get_n_items()):
        action_v = menu.get_item_attribute_value(i, "action", None)
        if action_v is not None:
            found.add(action_v.get_string())
        for link_name in ("section", "submenu"):
            link = menu.get_item_link(i, link_name)
            if link is not None:
                found.update(_menu_actions(link))
    return found


def test_ceiling_patterns_xml_scene_ir_and_native_mesh(tmp_path: Path) -> None:
    assert normalize_ceiling_pattern("WOOD_PLANK") == "wood_plank"
    assert normalize_ceiling_pattern("invalid") == "none"
    assert len(CEILING_PATTERNS) >= 8

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    room = Room([(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)], height=96.0)
    room.ceiling_type = "flat"
    room.ceiling_pattern = "wood_plank"
    room.ceiling_pattern_rotation = 45.0
    room.ceiling_pattern_scale = 1.5
    room.ceiling_color = (0.7, 0.55, 0.4)
    canvas.rooms.append(room)

    xml_path = tmp_path / "ceil_pat.xml"
    save_project(canvas, 800, 600, str(xml_path))

    reloaded = canvas_area.create_canvas_area(cfg)
    open_project(reloaded, str(xml_path))
    assert reloaded.rooms[0].ceiling_pattern == "wood_plank"
    assert reloaded.rooms[0].ceiling_pattern_rotation == pytest.approx(45.0)
    assert reloaded.rooms[0].ceiling_pattern_scale == pytest.approx(1.5)
    assert reloaded.rooms[0].ceiling_color == pytest.approx((0.7, 0.55, 0.4))

    ir = build_scene_ir_from_canvas(reloaded)
    assert ir.rooms[0].ceiling_pattern == "wood_plank"
    assert ir.rooms[0].ceiling_pattern_rotation_deg == pytest.approx(45.0)
    assert ir.rooms[0].ceiling_pattern_scale == pytest.approx(1.5)
    assert ir.rooms[0].ceiling_color == pytest.approx((0.7, 0.55, 0.4))

    if native_3d.is_native_3d_available():
        echoed = native_3d.echo_scene_ir(ir)
        assert echoed["rooms"][0]["ceiling_pattern"] == "wood_plank"
        assert echoed["rooms"][0]["ceiling_color"] == pytest.approx([0.7, 0.55, 0.4])

    # Legacy XML without new tags defaults cleanly
    legacy = xml_path.read_text(encoding="utf-8")
    for tag in ("CeilingPattern", "CeilingPatternRotation", "CeilingPatternScale", "CeilingColor"):
        start = legacy.find(f"<{tag}>")
        end = legacy.find(f"</{tag}>")
        if start != -1 and end != -1:
            legacy = legacy[:start] + legacy[end + len(tag) + 3:]
    legacy_path = tmp_path / "legacy_ceil.xml"
    legacy_path.write_text(legacy, encoding="utf-8")
    legacy_canvas = canvas_area.create_canvas_area(cfg)
    open_project(legacy_canvas, str(legacy_path))
    assert legacy_canvas.rooms[0].ceiling_pattern == "none"
    assert legacy_canvas.rooms[0].ceiling_pattern_rotation == pytest.approx(0.0)
    assert legacy_canvas.rooms[0].ceiling_pattern_scale == pytest.approx(1.0)
    assert legacy_canvas.rooms[0].ceiling_color is None


def test_room_properties_widget_ceiling_pattern_and_3d_brush() -> None:
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    rm = Room([(0.0, 0.0), (144.0, 0.0), (144.0, 120.0), (0.0, 120.0)], height=96.0)
    rm.ceiling_type = "flat"
    canvas.rooms.append(rm)

    widget = RoomPropertiesWidget()
    widget.canvas = canvas
    widget.set_room([rm])
    assert widget.ceiling_finish_box.get_visible() is True
    widget.ceiling_pattern_combo.set_active_id("shiplap")
    assert rm.ceiling_pattern == "shiplap"
    widget.ceiling_pattern_rotation_spin.set_value(90.0)
    assert rm.ceiling_pattern_rotation == pytest.approx(90.0)
    widget.ceiling_pattern_scale_spin.set_value(1.25)
    assert rm.ceiling_pattern_scale == pytest.approx(1.25)

    widget.ceiling_type_combo.set_active_id("none")
    assert widget.ceiling_finish_box.get_visible() is False

    # 3D Paint Brush paints & samples Ceiling separately from Floor
    ctrl = Editor3DController()
    ctrl.tool = "paint"
    ctrl.brush.ceiling_pattern = "tin_tile"
    ctrl.brush.ceiling_color = "#C8B8A6"
    hit_ceil = native_3d.PickHit(
        entity_id=rm.identifier,
        entity_kind="room",
        sub_part="Ceiling",
        world_pos_m=(1.0, 1.0, 2.4),
        normal=(0.0, 0.0, -1.0),
        distance_m=2.0,
    )
    res = ctrl.handle_click(canvas, hit_ceil, shift=False, alt=False)
    assert res.mutated is True
    assert rm.ceiling_pattern == "tin_tile"
    assert "Painted ceiling" in res.hud_message

    ctrl.brush.ceiling_pattern = "none"
    res_sample = ctrl.handle_click(canvas, hit_ceil, shift=False, alt=True)
    assert res_sample.brush_sampled is True
    assert ctrl.brush.ceiling_pattern == "tin_tile"
    assert "Sampled ceiling" in res_sample.hud_message


def test_obj_export_native_menu_and_command_palette(tmp_path: Path) -> None:
    if not native_3d.is_native_3d_available():
        pytest.skip("compiled _native_3d extension unavailable")

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))
    ir = build_scene_ir_from_canvas(canvas)

    obj_path = tmp_path / "exported_house.obj"
    mtl_path = tmp_path / "exported_house.mtl"
    nbytes = native_3d.export_scene_obj(ir, obj_path)
    assert nbytes > 100
    assert obj_path.is_file()
    assert mtl_path.is_file()
    obj_text = obj_path.read_text(encoding="utf-8")
    mtl_text = mtl_path.read_text(encoding="utf-8")
    assert "mtllib exported_house.mtl" in obj_text
    assert "\nv " in obj_text
    assert "\nf " in obj_text
    assert "newmtl " in mtl_text

    # Menu action exists under File -> Export
    menu_actions = _menu_actions(file_menu.build_file_menu_model())
    assert "app.export_obj" in menu_actions

    # Command palette indexes export.obj
    dummy_app = SimpleNamespace(
        canvas=canvas,
        show_export_obj_dialog=MagicMock(),
    )
    cmds = {c.command_id: c for c in build_command_catalog(dummy_app)}
    assert "export.obj" in cmds
    cmds["export.obj"].callback()
    dummy_app.show_export_obj_dialog.assert_called_once()


def test_section_cut_math_and_native_integration() -> None:
    st_x = SectionCutState(enabled=True, preset="x", azimuth_deg=0.0, tilt_deg=0.0, offset_m=1.2)
    assert st_x.normal_vector() == pytest.approx((1.0, 0.0, 0.0))

    st_flip = SectionCutState(enabled=True, preset="x", azimuth_deg=0.0, tilt_deg=0.0, flipped=True)
    assert st_flip.normal_vector() == pytest.approx((-1.0, 0.0, 0.0))

    st_angled = SectionCutState(enabled=True, preset="custom", azimuth_deg=90.0, tilt_deg=30.0)
    nx, ny, nz = st_angled.normal_vector()
    assert nx == pytest.approx(0.0, abs=1e-6)
    assert ny == pytest.approx(math.cos(math.radians(30.0)))
    assert nz == pytest.approx(0.5)

    lo, hi = bounds_offset_range((1.0, 0.0, 0.0), (-3.0, -2.0, 0.0), (5.0, 4.0, 3.0))
    assert lo == pytest.approx(-3.25)
    assert hi == pytest.approx(5.25)

    quad, center, tip = section_plane_quad_and_handle(
        st_x, (-3.0, -2.0, 0.0), (5.0, 4.0, 3.0)
    )
    assert len(quad) == 4
    assert center[0] == pytest.approx(1.2)
    assert tip[0] > center[0]

    drag_off = ray_drag_offset_m(
        ray_origin=(2.5, -5.0, 1.5),
        ray_dir=(0.0, 1.0, 0.0),
        axis_origin=(0.0, 0.0, 1.5),
        axis_normal=(1.0, 0.0, 0.0),
    )
    assert drag_off == pytest.approx(2.5)

    rt = SectionCutState.from_dict(st_angled.to_dict())
    assert rt.to_dict() == st_angled.to_dict()

    if native_3d.is_native_3d_available():
        cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
        canvas = canvas_area.create_canvas_area(cfg)
        open_project(canvas, str(SIMPLE_HOUSE_XML))
        session = native_3d.create_native_session()
        session.load_scene(build_scene_ir_from_canvas(canvas).to_json())
        bmin, bmax = session.scene_bounds()
        assert bmax[0] > bmin[0]
        ndc = session.project_world_point(0.0, 0.0, 1.0)
        assert ndc is not None and len(ndc) == 3
        session.set_section_plane(True, (1.0, 0.0, 0.0), 0.0, True)
        session.clear_section_plane()


def test_builtin_camera_bookmarks_persistence_and_esk_roundtrip(tmp_path: Path) -> None:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))

    cam_a = json.dumps({"mode": "orbit", "target": [0, 0, 1], "distance": 12.0})
    cam_b = json.dumps({"mode": "orbit", "target": [1, 2, 1], "distance": 8.0})
    bm1 = save_builtin_camera_bookmark(
        canvas, "Front Hero", {"camera_state_json": cam_a, "render_style": "clay"}
    )
    assert bm1["view_id"].startswith("view3d")
    bm_auto = save_builtin_camera_bookmark(canvas, "", {"camera_state_json": cam_b})
    assert bm_auto["name"] == "View 2"

    # Case-insensitive duplicate name updates in place
    bm1_upd = save_builtin_camera_bookmark(
        canvas, "front hero", {"camera_state_json": cam_b, "render_style": "sketch"}
    )
    assert bm1_upd["view_id"] == bm1["view_id"]
    listed = list_builtin_camera_bookmarks(canvas)
    assert len(listed) == 2
    assert listed[0]["render_style"] == "sketch"

    # .esk round-trip preserves saved_views
    esk_path = tmp_path / "bookmarks.esk"
    save_esk_project(canvas, 800, 600, esk_path)
    canvas2 = canvas_area.create_canvas_area(cfg)
    open_esk_project(canvas2, esk_path)
    assert len(list_builtin_camera_bookmarks(canvas2)) == 2

    # XML round-trip preserves Views3D / saved_views
    xml_path = tmp_path / "bookmarks.xml"
    save_project(canvas, 800, 600, str(xml_path))
    canvas3 = canvas_area.create_canvas_area(cfg)
    open_project(canvas3, str(xml_path))
    assert len(list_builtin_camera_bookmarks(canvas3)) == 2

    assert delete_builtin_camera_bookmark(canvas, bm_auto["view_id"]) is True
    assert len(list_builtin_camera_bookmarks(canvas)) == 1
    assert normalize_saved_views("bad") == []


def test_viewport_3d_bookmarks_sections_and_obj_ui(tmp_path: Path) -> None:
    _require_gtk_display()
    if not native_3d.is_native_3d_available():
        pytest.skip("compiled _native_3d extension unavailable")

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))

    obj_clicks: list[bool] = []
    widget = Viewport3DWidget(canvas, on_export_obj=lambda: obj_clicks.append(True))
    widget.sync_from_canvas()

    # Saved views box is visible even with no Pro plugin provider
    assert widget._saved_views_box.get_visible() is True  # noqa: SLF001
    assert widget._render_all_views_btn.get_visible() is False  # noqa: SLF001

    widget.set_render_style("clay")
    widget.set_section_cut_preset("x")
    saved = widget.save_current_camera_bookmark("Kitchen Cut")
    assert saved is not None
    assert saved["render_style"] == "clay"
    assert saved["section_cut"]["enabled"] is True

    # get_view_state preserves saved_views and section_cut
    vs = widget.get_view_state()
    assert "saved_views" in vs and len(vs["saved_views"]) == 1
    assert vs["section_cut"]["enabled"] is True

    # Mutate style & reset section, then restore bookmark
    widget.set_render_style("textured")
    widget.reset_section_cut()
    assert widget._section_state.enabled is False  # noqa: SLF001
    assert widget.jump_to_camera_bookmark(saved["view_id"]) is True
    assert widget._section_state.enabled is True  # noqa: SLF001

    # Section overlay draws safely under Cairo without error
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
    cr = cairo.Context(surf)
    widget._on_section_overlay_draw(widget._section_overlay, cr, 320, 240)  # noqa: SLF001

    # Export OBJ via widget
    out_obj = tmp_path / "ui_house.obj"
    assert widget.export_obj_to_path(str(out_obj)) > 100
    assert out_obj.is_file()
    assert tmp_path.joinpath("ui_house.mtl").is_file()

    # Command palette exposes save_view, dynamic bookmark, and section commands
    dummy_app = SimpleNamespace(canvas=canvas, viewport_3d=widget, view_mode="3d")
    cmds = {c.command_id: c for c in build_command_catalog(dummy_app)}
    assert "view3d.camera.save_view" in cmds
    assert f"view3d.saved_view.{saved['view_id']}" in cmds
    assert "view3d.section.toggle" in cmds
    assert "view3d.section.flip" in cmds
    assert "view3d.section.reset" in cmds

    # Escape closes HUD panel when open
    widget._floors_btn.set_active(True)  # noqa: SLF001
    assert widget._on_key_pressed(  # noqa: SLF001
        None, Gdk.KEY_Escape, 0, Gdk.ModifierType(0)
    ) is True
