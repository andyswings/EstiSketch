"""Regression tests for Stage 5 radial/diameter dimensions, text styles, and associative dims."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import cairo
import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Dialogs.properties_dock import (  # noqa: E402
    DimensionPropertiesWidget,
    TextPropertiesWidget,
)
from EstiSketch.components import Arc, Circle, Dimension, Text, Wall  # noqa: E402
from EstiSketch.geometry.annotations import (  # noqa: E402
    dimension_value_inches,
    find_radial_target_at,
    find_wall_endpoint_link,
    format_dimension_label,
    radial_dimension_geometry,
    sync_associative_dimensions,
    wall_face_endpoints,
)
from EstiSketch.geometry.text_styles import (  # noqa: E402
    BUILTIN_TEXT_STYLES,
    TextStylePreset,
    apply_text_style,
    delete_user_text_style,
    get_text_style,
    load_text_styles,
    save_user_text_style,
)
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.toolbar import create_toolbar  # noqa: E402
from EstiSketch.ui.command_registry import build_command_catalog  # noqa: E402
from EstiSketch.ui.context_actions import resolve_context_actions  # noqa: E402


class _StubConverter:
    def __init__(self, unit: str = "imperial") -> None:
        self.unit = unit

    def format_measurement(self, inches: float, use_fraction: bool = False) -> str:
        if self.unit == "metric":
            return f"{inches * 0.0254:.2f} m"
        return f'{inches:.1f}"'


def _make_canvas() -> canvas_area.CanvasArea:
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    return canvas_area.create_canvas_area(cfg)


def test_radial_diameter_geometry_targeting_and_formatting() -> None:
    """Radial/diameter helpers match Circle, Arc, and curved Wall and format R/Ø labels."""
    circle = Circle(center=(100.0, 80.0), radius=24.0, identifier="circle_1")
    arc = Arc(
        center=(250.0, 80.0),
        radius=36.0,
        start_angle=0.0,
        end_angle=math.pi / 2.0,
        identifier="arc_1",
    )
    curved = Wall(
        start=(0.0, 200.0),
        end=(48.0, 200.0),
        width=6.0,
        height=96.0,
        identifier="wall_arc_1",
        is_curved=True,
        arc_center=(24.0, 200.0),
        arc_radius=24.0,
    )
    stub = SimpleNamespace(circles=[circle], arcs=[arc], wall_sets=[[curved]])

    hit_c = find_radial_target_at(stub, (124.0, 80.0), 4.0)
    assert hit_c is not None and hit_c[0] == "circle" and hit_c[3] == pytest.approx(24.0)

    hit_a = find_radial_target_at(stub, (250.0, 116.0), 4.0)
    assert hit_a is not None and hit_a[0] == "arc" and hit_a[3] == pytest.approx(36.0)

    hit_w = find_radial_target_at(stub, (24.0, 224.0), 4.0)
    assert hit_w is not None and hit_w[0] == "wall" and hit_w[3] == pytest.approx(24.0)

    dim_r = Dimension(
        start=(100.0, 80.0),
        end=(124.0, 80.0),
        offset=10.0,
        dimension_type="radial",
        radius=24.0,
    )
    dim_d = Dimension(
        start=(100.0, 80.0),
        end=(124.0, 80.0),
        offset=10.0,
        dimension_type="diameter",
        radius=24.0,
    )
    assert dimension_value_inches(dim_r) == pytest.approx(24.0)
    assert dimension_value_inches(dim_d) == pytest.approx(48.0)
    assert format_dimension_label(dim_r, _StubConverter("imperial")) == 'R 24.0"'
    assert format_dimension_label(dim_d, _StubConverter("imperial")) == '\u00d8 48.0"'
    assert format_dimension_label(dim_r, _StubConverter("metric")).startswith("R ")
    assert format_dimension_label(dim_d, _StubConverter("metric")).startswith("\u00d8 ")

    _c, start_pt, end_pt, tip_pt, radius = radial_dimension_geometry(dim_d)
    assert radius == pytest.approx(24.0)
    assert start_pt == pytest.approx((76.0, 80.0))
    assert end_pt == pytest.approx((124.0, 80.0))
    assert tip_pt == pytest.approx((134.0, 80.0))


def test_radial_and_diameter_dimensions_render_on_cairo() -> None:
    """Radial and diameter dimensions render visible ink onto a Cairo ImageSurface."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")
    canvas = _make_canvas()
    canvas.dimensions.append(
        Dimension(
            start=(100.0, 100.0),
            end=(130.0, 100.0),
            offset=14.0,
            dimension_type="radial",
            radius=30.0,
        )
    )
    canvas.dimensions.append(
        Dimension(
            start=(200.0, 100.0),
            end=(224.0, 124.0),
            offset=10.0,
            dimension_type="diameter",
            radius=33.94,
        )
    )
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 640, 480)
    cr = cairo.Context(surface)
    cr.set_source_rgb(1.0, 1.0, 1.0)
    cr.paint()
    canvas.draw_dimensions(cr)
    surface.flush()
    data = bytes(surface.get_data())
    dark_px = sum(
        1 for i in range(0, len(data), 4) if data[i] < 200 or data[i + 1] < 200 or data[i + 2] < 200
    )
    assert dark_px > 40


def test_associative_dimensions_track_wall_and_circle_and_unlink_on_delete() -> None:
    """Associative dims update live, obey associative=False, and unlink when deleted."""
    wall = Wall(start=(0.0, 0.0), end=(120.0, 0.0), width=6.0, height=96.0, identifier="wall_1")
    circle = Circle(center=(200.0, 100.0), radius=20.0, identifier="circle_1")
    stub = SimpleNamespace(wall_sets=[[wall]], circles=[circle], arcs=[], dimensions=[])

    # Early-out with zero associative dims
    stub.dimensions = [
        Dimension(start=(0.0, 0.0), end=(50.0, 0.0), offset=12.0, associative=False)
    ]
    assert sync_associative_dimensions(stub) == 0

    face_pts = wall_face_endpoints(wall, 1)
    assert face_pts is not None
    link = find_wall_endpoint_link(stub, face_pts[0], face_pts[1])
    assert link == ("wall_1", 1, False)

    lin_dim = Dimension(
        start=face_pts[0],
        end=face_pts[1],
        offset=12.0,
        dimension_type="linear",
        associative=True,
        target_type="wall",
        target_id="wall_1",
        target_side=1,
    )
    rad_dim = Dimension(
        start=(200.0, 100.0),
        end=(220.0, 100.0),  # 0 rad leader angle
        offset=8.0,
        dimension_type="radial",
        associative=True,
        target_type="circle",
        target_id="circle_1",
        radius=20.0,
    )
    stub.dimensions = [lin_dim, rad_dim]

    wall.end = (168.0, 0.0)
    circle.center = (240.0, 120.0)
    circle.radius = 32.0
    assert sync_associative_dimensions(stub) == 2
    assert lin_dim.end == pytest.approx((168.0, 3.0))
    assert rad_dim.start == pytest.approx((240.0, 120.0))
    assert rad_dim.radius == pytest.approx(32.0)
    assert rad_dim.end == pytest.approx((272.0, 120.0))

    # Turning off associative freezes the dimension
    lin_dim.associative = False
    wall.end = (200.0, 0.0)
    assert sync_associative_dimensions(stub) == 0
    assert lin_dim.end == pytest.approx((168.0, 3.0))

    # Deleting the linked circle unlinks cleanly while preserving last measured values
    stub.circles = []
    assert sync_associative_dimensions(stub) == 1
    assert rad_dim.target_id == ""
    assert rad_dim.associative is False
    assert rad_dim.radius == pytest.approx(32.0)


def test_text_styles_persistence_and_application(tmp_path: Path) -> None:
    """Built-in and user-saved text styles round-trip cleanly and apply to Text objects."""
    assert len(BUILTIN_TEXT_STYLES) >= 5
    styles_initial = load_text_styles(config_dir=tmp_path)
    assert len(styles_initial) == len(BUILTIN_TEXT_STYLES)

    saved = save_user_text_style(
        TextStylePreset(
            style_id="",
            name="Permit Note",
            font_family="Monospace",
            font_size=15.0,
            bold=True,
            italic=False,
            underline=True,
            color=(0.1, 0.3, 0.7),
        ),
        config_dir=tmp_path,
    )
    assert saved.builtin is False
    assert get_text_style(saved.style_id, config_dir=tmp_path) == saved

    text_obj = Text(x=10.0, y=20.0, content="Note")
    apply_text_style(text_obj, saved)
    assert text_obj.style_id == saved.style_id
    assert text_obj.font_family == "Monospace"
    assert text_obj.font_size == pytest.approx(15.0)
    assert text_obj.bold is True
    assert text_obj.underline is True
    assert text_obj.color == pytest.approx((0.1, 0.3, 0.7))

    assert delete_user_text_style(saved.style_id, config_dir=tmp_path) is True
    assert get_text_style(saved.style_id, config_dir=tmp_path) is None


def test_xml_persistence_round_trip_and_legacy_defaults(tmp_path: Path) -> None:
    """XML save/load preserves radial/associative dims & text styles with legacy defaults."""
    canvas = _make_canvas()
    canvas.texts.append(
        Text(
            x=12.0,
            y=24.0,
            content="Callout",
            style_id="code_warning",
            color=(0.75, 0.12, 0.12),
            identifier="text_1",
        )
    )
    canvas.dimensions.append(
        Dimension(
            start=(10.0, 10.0),
            end=(34.0, 10.0),
            offset=8.0,
            identifier="dim_r1",
            dimension_type="diameter",
            associative=True,
            target_type="circle",
            target_id="circle_99",
            target_side=0,
            radius=24.0,
        )
    )
    out_xml = tmp_path / "annotations.xml"
    save_project(canvas, 1200, 800, str(out_xml))

    reloaded = _make_canvas()
    open_project(reloaded, str(out_xml))
    assert reloaded.texts[0].style_id == "code_warning"
    assert reloaded.texts[0].color == pytest.approx((0.75, 0.12, 0.12))
    rdim = reloaded.dimensions[0]
    assert rdim.dimension_type == "diameter"
    assert rdim.associative is True
    assert rdim.target_type == "circle"
    assert rdim.target_id == "circle_99"
    assert rdim.radius == pytest.approx(24.0)

    # Legacy XML without new attributes defaults safely
    legacy_xml = tmp_path / "legacy.xml"
    tree = ET.parse(out_xml)
    for d_elem in tree.getroot().findall(".//Dimension"):
        for attr in ("dimension_type", "associative", "target_type", "target_id", "radius"):
            d_elem.attrib.pop(attr, None)
    for t_elem in tree.getroot().findall(".//Text"):
        for attr in ("style_id", "color_r", "color_g", "color_b"):
            t_elem.attrib.pop(attr, None)
    tree.write(legacy_xml)

    leg_canvas = _make_canvas()
    open_project(leg_canvas, str(legacy_xml))
    assert leg_canvas.dimensions[0].dimension_type == "linear"
    assert leg_canvas.dimensions[0].associative is False
    assert leg_canvas.texts[0].style_id == ""


def test_ui_widgets_toolbar_context_actions_and_commands() -> None:
    """Properties widgets, toolbar, context bar, and Command Palette expose new features."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    canvas = _make_canvas()
    dim = Dimension(
        start=(0.0, 0.0),
        end=(24.0, 0.0),
        offset=6.0,
        dimension_type="radial",
        radius=24.0,
        associative=True,
        target_type="circle",
        target_id="c_1",
    )
    dim_widget = DimensionPropertiesWidget()
    dim_widget.canvas = canvas
    dim_widget.set_dimension(dim)
    assert dim_widget.dim_type_row.get_visible() is True
    assert dim_widget.measurement_label.get_text().startswith("R ")
    dim_widget.dim_type_combo.set_active(1)
    assert dim.dimension_type == "diameter"
    assert dim_widget.measurement_label.get_text().startswith("\u00d8 ")
    assert dim_widget.associative_check.get_active() is True

    text_obj = Text(x=0.0, y=0.0, content="Hello")
    txt_widget = TextPropertiesWidget()
    txt_widget.canvas = canvas
    txt_widget.set_text(text_obj)
    txt_widget.style_combo.set_active(1)  # room_label
    assert text_obj.style_id == "room_label"
    assert text_obj.bold is True

    cfg_stub = SimpleNamespace(
        SAVE_LABEL="Save",
        OPEN_LABEL="Open",
        EXPORT_LABEL="Export",
        DRAW_WALLS_LABEL="Draw Walls",
        DRAW_ROOMS_LABEL="Draw Rooms",
        ADD_DOORS_LABEL="Add Doors",
        ADD_WINDOWS_LABEL="Add Windows",
        ADD_DIMENSION_LABEL="Add Dimension",
        ADD_TEXT_LABEL="Add Text",
        SETTINGS_LABEL="Settings",
        HELP_LABEL="Help",
    )
    _tb, tool_buttons, _extra, _info = create_toolbar(cfg_stub, {}, canvas)
    assert "add_radial_dimension" in tool_buttons

    canvas.tool_mode = "add_radial_dimension"
    canvas.selected_items = []
    ctx_dim = resolve_context_actions(canvas)
    assert {a.action_id for a in ctx_dim.actions} == {
        "dim.mode.linear",
        "dim.mode.radial",
        "dim.mode.diameter",
    }

    canvas.tool_mode = "add_text"
    ctx_txt = resolve_context_actions(canvas)
    assert any(a.action_id.startswith("text.style.") for a in ctx_txt.actions)

    app_stub = SimpleNamespace(canvas=canvas, config=canvas.config, viewport_3d=None)
    cmd_ids = {c.command_id for c in build_command_catalog(app_stub)}
    assert "tool.add_radial_dimension" in cmd_ids
    assert "text.style.room_label" in cmd_ids


def test_box_select_radial_and_diameter_dimensions() -> None:
    """Box selection intersects radial and diameter dimensions in model coordinates."""
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")
    canvas = _make_canvas()
    dim_r = Dimension(
        start=(100.0, 100.0),
        end=(130.0, 100.0),
        offset=14.0,
        dimension_type="radial",
        radius=30.0,
    )
    dim_d = Dimension(
        start=(300.0, 100.0),
        end=(324.0, 100.0),
        offset=10.0,
        dimension_type="diameter",
        radius=24.0,
    )
    canvas.dimensions.extend([dim_r, dim_d])

    def _box_select(start: tuple[float, float], end: tuple[float, float]) -> list[object]:
        canvas.tool_mode = "pointer"
        canvas.selected_items = []
        canvas.box_selecting = True
        canvas.box_select_start = start
        canvas.box_select_end = end
        canvas.on_drag_end(None, 0.0, 0.0)
        return [
            item["object"]
            for item in canvas.selected_items
            if item.get("type") == "dimension"
        ]

    # Box covering both radial and diameter dimensions selects both.
    both = _box_select((80.0, 60.0), (360.0, 140.0))
    assert dim_r in both
    assert dim_d in both

    # Box covering only the radial dimension selects only it.
    only_r = _box_select((90.0, 80.0), (160.0, 120.0))
    assert only_r == [dim_r]

    # Box far away selects neither.
    none_sel = _box_select((500.0, 500.0), (600.0, 600.0))
    assert none_sel == []
