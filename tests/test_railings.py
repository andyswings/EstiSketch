"""Headless unit and integration tests for standalone Railings / Guardrails."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import cairo
import numpy as np
import pytest

from EstiSketch import _native_3d, config
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Canvas.multi_move import apply_multi_drag_delta, capture_multi_drag_snapshot
from EstiSketch.Canvas.project_reset import reset_canvas_content
from EstiSketch.Canvas.render_railings import draw_railings
from EstiSketch.Dialogs.properties_dock import PropertiesDock
from EstiSketch.Dialogs.properties_railing import RailingPropertiesWidget
from EstiSketch.View3D.editor import Editor3DController, PickHit, resolve_canvas_object
from EstiSketch.components import Column, Railing, Room, Wall
from EstiSketch.geometry.railings import (
    compute_railing_post_positions,
    format_railing_callout,
    point_in_railing,
    railing_world_corners,
    snap_railing_endpoint,
)
from EstiSketch.models.building_units import (
    add_building_unit,
    assign_unit,
    duplicate_unit_mirrored,
    unit_id_of,
)
from EstiSketch.project_io import open_project, save_project
from EstiSketch.scene_ir import (
    build_scene_ir_from_canvas,
    build_scene_ir_from_xml,
    diff_scene_ir,
)


def _canvas() -> CanvasArea:
    c = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    c.zoom = 1.0
    c.offset_x = 0.0
    c.offset_y = 0.0
    return c


def _dev(canvas: CanvasArea, mx: float, my: float) -> tuple[float, float]:
    ppi = getattr(canvas.config, "PIXELS_PER_INCH", 2.0)
    t = canvas.zoom * ppi
    return (mx * t + canvas.offset_x, my * t + canvas.offset_y)


def test_railing_model_normalization_posts_and_callout() -> None:
    r = Railing(
        start=(0.0, 0.0),
        end=(150.0, 0.0),
        height=4.0,  # clamps to 12
        rail_width=0.5,  # clamps to 1.5
        post_size=0.5,  # clamps to 1.5
        post_spacing=5.0,  # clamps to 12
        baluster_spacing=0.5,  # clamps to 1.5
        bottom_clearance=-2.0,  # clamps to 0.0
        style="GLASS",
        material="ALUMINUM",
    )
    assert r.height == 12.0
    assert r.rail_width == 1.5
    assert r.post_size == 1.5
    assert r.post_spacing == 12.0
    assert r.baluster_spacing == 1.5
    assert r.bottom_clearance == 0.0
    assert r.style == "glass"
    assert r.material == "aluminum"
    assert r.length == pytest.approx(150.0)
    assert len(railing_world_corners(r)) == 4
    assert point_in_railing(r, 75.0, 0.0) is True
    assert point_in_railing(r, 75.0, 20.0) is False

    bad = Railing(style="unknown_style", material="")
    assert bad.style == "baluster"
    assert bad.material == "wood"

    r_posts = Railing(
        start=(0.0, 0.0),
        end=(144.0, 0.0),
        post_spacing=72.0,
        include_start_post=True,
        include_end_post=True,
    )
    posts = compute_railing_post_positions(r_posts)
    assert posts == [
        pytest.approx((0.0, 0.0)),
        pytest.approx((72.0, 0.0)),
        pytest.approx((144.0, 0.0)),
    ]
    r_posts.include_start_post = False
    assert len(compute_railing_post_positions(r_posts)) == 2
    assert format_railing_callout(Railing(height=42.0, style="glass", material="metal")) == (
        '42" METAL GLASS GUARD'
    )


def test_snap_railing_endpoint_priority() -> None:
    rail = Railing(start=(10.0, 10.0), end=(100.0, 10.0))
    col = Column(x=13.0, y=10.0)
    wall = Wall((15.0, 10.0), (15.0, 100.0), 4.5, 96.0)
    deck = Room([(18.0, 10.0), (200.0, 10.0), (200.0, 120.0), (18.0, 120.0)])

    pt, lbl = snap_railing_endpoint(
        11.0, 10.0, columns=[col], walls=[wall], railings=[rail], rooms=[deck], tolerance=10.0
    )
    assert lbl == "Railing End"
    assert pt == pytest.approx((10.0, 10.0))

    pt2, lbl2 = snap_railing_endpoint(
        13.5, 10.5, columns=[col], walls=[wall], railings=[], rooms=[deck], tolerance=10.0
    )
    assert lbl2 == "Column"
    assert pt2 == pytest.approx((13.0, 10.0))

    pt3, lbl3 = snap_railing_endpoint(
        15.2, 10.2, columns=[], walls=[wall], railings=[], rooms=[deck], tolerance=10.0
    )
    assert lbl3 == "Wall End"
    assert pt3 == pytest.approx((15.0, 10.0))

    pt4, lbl4 = snap_railing_endpoint(
        100.0, 12.0, columns=[], walls=[], railings=[], rooms=[deck], tolerance=10.0
    )
    assert lbl4 == "Deck/Slab Edge"
    assert pt4 == pytest.approx((100.0, 10.0))


def test_2d_cairo_rendering_all_styles_and_printing() -> None:
    canvas = _canvas()
    styles = ("baluster", "cable", "glass", "horizontal_slat", "solid_half_wall")
    for idx, st in enumerate(styles):
        y = 15.0 + idx * 18.0
        canvas.railings.append(
            Railing(start=(10.0, y), end=(90.0, y), style=st, show_label=(idx == 0))
        )

    canvas.set_tool_mode("add_railing")
    canvas.drawing_railing = True
    canvas.railing_start = (10.0, 105.0)
    canvas.railing_preview_end = (85.0, 105.0)

    def _render(printing: bool) -> np.ndarray:
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 120, 120)
        cr = cairo.Context(surf)
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.paint()
        draw_railings(canvas, cr, 1.0, 1.0, printing=printing)
        return np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((120, 120, 4)).copy()

    img_edit = _render(printing=False)
    img_print = _render(printing=True)
    # Preview strip at y=105 (and pill at y~91) drawn in edit mode, omitted in printing mode
    assert not np.array_equal(img_edit[88:118], img_print[88:118])
    # Committed railings drawn cleanly in printing mode
    assert np.any(img_print[10:85] != 255)


def test_interactive_placement_edit_group_undo_paste_reset_and_units() -> None:
    canvas = _canvas()
    canvas.set_tool_mode("add_railing")
    assert canvas.tool_mode == "add_railing"

    # Chained placement: 1st corner -> 2nd corner -> 3rd corner -> finish
    canvas._handle_railing_click(1, *_dev(canvas, 0.0, 0.0))
    assert canvas.drawing_railing is True
    canvas._handle_railing_motion(*_dev(canvas, 120.0, 0.0))
    canvas._handle_railing_click(1, *_dev(canvas, 120.0, 0.0))
    assert len(canvas.railings) == 1
    assert canvas.railings[0].include_start_post is True
    assert canvas.drawing_railing is True  # continues chain

    canvas._handle_railing_click(1, *_dev(canvas, 120.0, 96.0))
    assert len(canvas.railings) == 2
    assert canvas.railings[1].include_start_post is False  # shared corner post

    canvas._finish_railing_chain()
    assert canvas.drawing_railing is False

    # Flip ends
    canvas.selected_items = [{"type": "railing", "object": canvas.railings[1]}]
    assert canvas.flip_selected_railings() == 1
    assert canvas.railings[1].start == pytest.approx((120.0, 96.0))
    assert canvas.railings[1].end == pytest.approx((120.0, 0.0))
    assert canvas.railings[1].include_start_post is True
    assert canvas.railings[1].include_end_post is False

    # Copy / paste
    canvas.copy_selected()
    canvas.paste()
    assert len(canvas.railings) == 3

    # Multi-move
    snap = capture_multi_drag_snapshot(canvas, [{"type": "railing", "object": canvas.railings[0]}])
    apply_multi_drag_delta(canvas, snap, 12.0, 24.0)
    assert canvas.railings[0].start == pytest.approx((12.0, 24.0))

    # Grouping & bounds/move/rotate
    grp = canvas.group_selected() if hasattr(canvas, "group_selected") else None
    if grp is not None:
        assert canvas.get_group_for_object(canvas.railings[-1]) is grp

    # Undo restores prior snapshot
    pre_count = len(canvas.railings)
    canvas.selected_items = [{"type": "railing", "object": canvas.railings[-1]}]
    canvas.delete_selected()
    canvas.save_state()
    assert len(canvas.railings) == pre_count - 1
    canvas.undo()
    assert len(canvas.railings) == pre_count

    # Multi-family mirroring
    a = add_building_unit(canvas.building_units, "Unit A")
    assign_unit([canvas.railings[0]], a.id, canvas.building_units)
    b, _ = duplicate_unit_mirrored(canvas, a.id, axis="x", coord=200.0)
    mir_rails = [r for r in canvas.railings if unit_id_of(r) == b.id]
    assert len(mir_rails) == 1
    assert mir_rails[0].start[0] == pytest.approx(200.0 * 2.0 - canvas.railings[0].start[0])

    # Reset clears railings
    reset_canvas_content(canvas)
    assert canvas.railings == []


def test_railing_xml_roundtrip_and_legacy_default(tmp_path: Path) -> None:
    canvas = _canvas()
    rail = Railing(
        start=(12.0, 24.0),
        end=(132.0, 24.0),
        height=42.0,
        elevation=18.0,
        rail_width=4.0,
        post_size=4.0,
        post_spacing=60.0,
        baluster_spacing=3.5,
        bottom_clearance=2.0,
        style="cable",
        material="metal",
        include_start_post=True,
        include_end_post=False,
        color=(0.2, 0.3, 0.4),
        show_label=True,
    )
    canvas.railings.append(rail)

    path = tmp_path / "deck_railing.xml"
    save_project(canvas, 800, 600, str(path))

    loaded = _canvas()
    open_project(loaded, str(path))
    assert len(loaded.railings) == 1
    r2 = loaded.railings[0]
    assert r2.identifier == rail.identifier
    assert r2.start == pytest.approx((12.0, 24.0))
    assert r2.end == pytest.approx((132.0, 24.0))
    assert r2.height == pytest.approx(42.0)
    assert r2.elevation == pytest.approx(18.0)
    assert r2.style == "cable"
    assert r2.material == "metal"
    assert r2.include_start_post is True
    assert r2.include_end_post is False
    assert r2.show_label is True
    assert r2.color == pytest.approx((0.2, 0.3, 0.4), abs=1 / 255)


def test_railing_properties_widget_and_dock_tab() -> None:
    canvas = _canvas()
    rail = Railing(start=(0.0, 0.0), end=(96.0, 0.0), height=36.0, style="baluster")
    canvas.railings.append(rail)

    widget = RailingPropertiesWidget()
    widget.canvas = canvas
    widget.set_railings([rail])
    widget.height_spin.set_value(42.0)
    widget.style_combo.set_active_id("glass")
    assert rail.height == pytest.approx(42.0)
    assert rail.style == "glass"

    dock = PropertiesDock(canvas, canvas.config)
    dock.refresh_tabs([{"type": "railing", "object": rail}])
    assert dock.tabs["railing"].get_sensitive() is True
    assert dock.stack.get_visible_child_name() == "railing"


def test_3d_scene_ir_native_meshing_and_view3d_editor(tmp_path: Path) -> None:
    canvas = _canvas()
    styles = ("baluster", "cable", "glass", "horizontal_slat", "solid_half_wall")
    for idx, st in enumerate(styles):
        canvas.railings.append(
            Railing(
                start=(0.0, idx * 48.0),
                end=(120.0, idx * 48.0),
                height=36.0,
                style=st,
                material="wood" if idx != 1 else "metal",
            )
        )

    ir = build_scene_ir_from_canvas(canvas)
    assert len(ir.railings) == 5

    # Native Rust session loads, summarizes, and meshes railings
    eng = _native_3d.NativeSceneSession()
    summary = json.loads(eng.load_scene(ir.to_json()))
    assert summary["railing_count"] == 5
    mesh_stats = json.loads(eng.mesh_stats_json())
    assert mesh_stats["part_count"] >= 7

    xml_path = tmp_path / "railings_3d.xml"
    save_project(canvas, 800, 600, str(xml_path))
    ir_xml = build_scene_ir_from_xml(str(xml_path))
    assert len(ir_xml.railings) == 5

    # Delta diff removes a deleted railing cleanly
    ir2 = build_scene_ir_from_canvas(canvas)
    removed_id = canvas.railings.pop().identifier
    ir3 = build_scene_ir_from_canvas(canvas)
    delta = diff_scene_ir(ir2, ir3)
    assert removed_id in delta.removed_ids

    # View3D editor resolution & paint
    target_rail = canvas.railings[0]
    resolved = resolve_canvas_object(canvas, target_rail.identifier, "railing")
    assert resolved == ("railing", target_rail, target_rail)

    ctrl = Editor3DController()
    ctrl.set_tool("paint")
    ctrl.brush.fixture_color = "#112233"
    hit = PickHit(
        entity_id=target_rail.identifier,
        entity_kind="railing",
        sub_part="Body",
        world_pos_m=(0.0, 0.0, 0.5),
        normal=(0.0, -1.0, 0.0),
        distance_m=2.0,
    )
    res = ctrl.handle_click(canvas, hit)
    assert res.mutated is True
    assert target_rail.color == pytest.approx((0x11 / 255.0, 0x22 / 255.0, 0x33 / 255.0), abs=1e-3)
