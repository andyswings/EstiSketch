"""Regression tests for EstiSketch theme-adaptive GTK4 symbolic UI icons."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import cairo
import gi
import pytest

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402

from EstiSketch.toolbar import create_toolbar  # noqa: E402
from EstiSketch.ui.icons import (  # noqa: E402
    ICONS_DIR,
    create_icon_from_path,
    create_ui_icon,
    ui_icon_name,
    ui_icon_path,
)

EXPECTED_UI_ICONS: tuple[str, ...] = (
    "add_arc",
    "add_beam",
    "add_circle",
    "add_column",
    "add_column_array",
    "add_dimension",
    "add_dimension_chain",
    "add_doors",
    "add_fixture",
    "add_floor_opening",
    "add_kitchen_layout",
    "add_leader",
    "add_polyline",
    "add_radial_dimension",
    "add_railing",
    "add_roof_line",
    "add_text",
    "add_windows",
    "clear_history",
    "draw_cabinet_run",
    "draw_rooms",
    "draw_walls",
    "export",
    "help",
    "layers",
    "open",
    "panning",
    "pointer",
    "redo",
    "right_panel_close",
    "right_panel_open",
    "roof",
    "save",
    "settings",
    "stairs",
    "undo",
    "wall_properties",
    "zoom_in",
    "zoom_out",
    "zoom_reset",
)

DOCK_ICON_KEYS: tuple[str, ...] = (
    "right_panel_open",
    "right_panel_close",
    "wall_properties",
    "draw_rooms",
    "add_floor_opening",
    "add_fixture",
    "add_column",
    "add_beam",
    "add_railing",
    "add_text",
    "add_dimension",
    "add_dimension_chain",
    "add_leader",
    "add_windows",
    "add_doors",
    "add_circle",
    "add_arc",
    "add_polyline",
    "roof",
    "stairs",
)


def _render_symbolic_pixels(
    svg_path: Path,
    fg_rgba: tuple[float, float, float, float],
    size: int = 24,
) -> bytes:
    """Render a symbolic SVG through GTK4 and return raw ARGB32 bytes."""
    paintable = Gtk.IconPaintable.new_for_file(
        Gio.File.new_for_path(str(svg_path)),
        size,
        1,
    )
    rgba = Gdk.RGBA()
    rgba.red, rgba.green, rgba.blue, rgba.alpha = fg_rgba
    snapshot = Gtk.Snapshot.new()
    paintable.snapshot_symbolic(snapshot, size, size, [rgba])
    node = snapshot.to_node()
    assert node is not None, f"GTK4 produced no render node for {svg_path.name}"

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surface)
    node.draw(cr)
    surface.flush()
    return bytes(surface.get_data())


def _toolbar_config_stub() -> SimpleNamespace:
    return SimpleNamespace(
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


def test_all_ui_symbolic_svgs_and_app_logo_exist() -> None:
    """Every expected UI icon exists as a namespaced symbolic SVG and logo stays intact."""
    app_logo = ICONS_DIR / "estisketch.png"
    assert app_logo.is_file()
    assert app_logo.stat().st_size > 10_000

    for key in EXPECTED_UI_ICONS:
        svg_path = ui_icon_path(key)
        assert svg_path.is_file(), f"Missing symbolic SVG for {key}: {svg_path}"
        assert svg_path.name.startswith("estisketch-")
        assert svg_path.name.endswith("-symbolic.svg")

    leftover_pngs = sorted(
        p.name for p in ICONS_DIR.glob("*.png") if p.name != "estisketch.png"
    )
    assert leftover_pngs == [], f"Unexpected legacy PNG icons remain: {leftover_pngs}"


def test_symbolic_svgs_contain_only_filled_geometry() -> None:
    """All symbolic SVGs avoid stroke and fill='none' for GTK4 recolor compatibility."""
    svg_files = sorted(ICONS_DIR.glob("estisketch-*-symbolic.svg"))
    assert len(svg_files) == len(EXPECTED_UI_ICONS)

    for svg_path in svg_files:
        root = ET.parse(svg_path).getroot()
        assert root.attrib.get("viewBox") == "0 0 24 24", svg_path.name
        for elem in root.iter():
            for attr_name, attr_val in elem.attrib.items():
                assert not attr_name.startswith("stroke"), (
                    f"{svg_path.name} uses forbidden stroke attr {attr_name}"
                )
                if attr_name == "fill":
                    assert attr_val.strip().lower() != "none", (
                        f"{svg_path.name} uses forbidden fill='none'"
                    )


@pytest.mark.parametrize("icon_key", EXPECTED_UI_ICONS)
def test_symbolic_icon_renders_high_contrast_in_light_and_dark_modes(icon_key: str) -> None:
    """Each icon renders crisp visible pixels adopting both light and dark foreground RGB."""
    Gtk.init()
    svg_path = ui_icon_path(icon_key)

    light_fg = (0.15, 0.16, 0.18, 1.0)
    dark_fg = (0.94, 0.95, 0.97, 1.0)

    for mode_name, fg in (("light", light_fg), ("dark", dark_fg)):
        data = _render_symbolic_pixels(svg_path, fg, size=24)
        visible_px = 0
        opaque_samples: list[tuple[int, int, int]] = []
        for idx in range(0, len(data), 4):
            b, g, r, a = data[idx], data[idx + 1], data[idx + 2], data[idx + 3]
            if a > 20:
                visible_px += 1
            if a >= 250:
                # Cairo ARGB32 stores premultiplied alpha; un-premultiply edge samples.
                scale = 255.0 / a
                opaque_samples.append((
                    round(r * scale),
                    round(g * scale),
                    round(b * scale),
                ))

        assert 25 <= visible_px <= 440, (
            f"{icon_key} ({mode_name}) has unexpected visible pixel count: {visible_px}/576"
        )
        assert opaque_samples, f"{icon_key} ({mode_name}) has no solid opaque pixels"

        expected_rgb = tuple(round(c * 255) for c in fg[:3])
        r0, g0, b0 = opaque_samples[0]
        assert abs(r0 - expected_rgb[0]) <= 8
        assert abs(g0 - expected_rgb[1]) <= 8
        assert abs(b0 - expected_rgb[2]) <= 8


def test_ui_icon_helpers_and_toolbar_use_namespaced_symbolic_icons() -> None:
    """create_ui_icon, create_icon_from_path, and create_toolbar load symbolic names."""
    Gtk.init()
    assert ui_icon_name("draw_walls") == "estisketch-draw-walls-symbolic"
    assert ui_icon_name("help") == "estisketch-help-symbolic"
    assert (
        ui_icon_name("estisketch-save-symbolic") == "estisketch-save-symbolic"
    )

    for key in DOCK_ICON_KEYS:
        img = create_ui_icon(key, pixel_size=16)
        assert img.get_icon_name() == ui_icon_name(key)
        assert img.get_pixel_size() == 16

    sym_img = create_icon_from_path(ui_icon_path("save"), pixel_size=24)
    assert sym_img.get_storage_type() == Gtk.ImageType.PAINTABLE
    assert sym_img.get_pixel_size() == 24

    _tb, tool_buttons, extra_buttons, _info = create_toolbar(
        _toolbar_config_stub(),
        {},
        SimpleNamespace(),
    )
    all_buttons = {**tool_buttons, **extra_buttons}
    for btn_key, widget in all_buttons.items():
        child = widget.get_child()
        assert isinstance(child, Gtk.Image), f"{btn_key} child is not a Gtk.Image"
        icon_name = child.get_icon_name()
        assert icon_name is not None and icon_name.startswith("estisketch-"), (
            f"{btn_key} icon name {icon_name!r} is not namespaced"
        )
        assert icon_name.endswith("-symbolic"), (
            f"{btn_key} icon name {icon_name!r} is not symbolic"
        )
