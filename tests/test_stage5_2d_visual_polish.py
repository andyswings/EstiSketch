"""Tests for Stage 5 2D & UI Visual Polish: themes, styles, color-by-layer, line weights."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402

from EstiSketch import config, file_menu  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Canvas.canvas_themes import (  # noqa: E402
    adapt_ink_color,
    normalize_canvas_theme,
    normalize_render_style_2d,
    normalize_ui_theme,
    resolve_canvas_palette,
)
from EstiSketch.Canvas.stroke_utils import (  # noqa: E402
    dash_pattern_for_style,
    resolve_layer_color,
    resolve_line_style,
    resolve_object_color,
    resolve_stroke_width,
)
from EstiSketch.Dialogs.layers_panel import LayersPanel  # noqa: E402
from EstiSketch.Dialogs.properties_chrome import ObjectIdentityBar  # noqa: E402
from EstiSketch.components import Circle, Layer, Polyline  # noqa: E402
from EstiSketch.project_io import open_project, save_project  # noqa: E402
from EstiSketch.settings_schema import SETTINGS_PAGES, normalize_settings  # noqa: E402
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


def test_canvas_themes_and_2d_styles_resolution() -> None:
    assert normalize_ui_theme("DARK") == "dark"
    assert normalize_ui_theme("bad") == "system"
    assert normalize_canvas_theme("warm_paper") == "warm_paper"
    assert normalize_canvas_theme("unknown") == "auto"
    assert normalize_render_style_2d("Blueprint") == "blueprint"
    assert normalize_render_style_2d("unknown") == "standard"

    cfg_dark = SimpleNamespace(UI_THEME="dark", CANVAS_THEME="auto", RENDER_STYLE_2D="standard")
    pal_dark = resolve_canvas_palette(cfg_dark)
    assert pal_dark.dark_canvas is True
    assert adapt_ink_color((0.0, 0.0, 0.0), pal_dark) == pal_dark.ink
    # Bright custom color stays unchanged on dark canvas
    assert adapt_ink_color((0.9, 0.2, 0.2), pal_dark) == (0.9, 0.2, 0.2)

    # Printing overrides dark canvas to crisp white paper
    pal_print = resolve_canvas_palette(cfg_dark, printing=True)
    assert pal_print.dark_canvas is False
    assert pal_print.bg == (1.0, 1.0, 1.0)

    # Blueprint stays blue even when printing
    cfg_bp = SimpleNamespace(UI_THEME="light", CANVAS_THEME="auto", RENDER_STYLE_2D="blueprint")
    pal_bp = resolve_canvas_palette(cfg_bp, printing=True)
    assert pal_bp.dark_canvas is True
    assert pal_bp.bg[2] > pal_bp.bg[0]

    cfg_sk = SimpleNamespace(UI_THEME="light", CANVAS_THEME="auto", RENDER_STYLE_2D="sketch")
    assert resolve_canvas_palette(cfg_sk).sketch_overrun is True

    cfg_pr = SimpleNamespace(UI_THEME="light", CANVAS_THEME="auto", RENDER_STYLE_2D="presentation")
    assert resolve_canvas_palette(cfg_pr).wall_shadow is True


def test_stroke_utils_color_by_layer_line_styles_and_weights() -> None:
    lyr = Layer(
        id="l1",
        name="Walls",
        color=(0.2, 0.6, 0.8),
        line_weight="thick",
        line_style="dashdot",
    )
    cfg = SimpleNamespace(COLOR_BY_LAYER=False, SHOW_LINE_WEIGHTS=True)
    canvas = SimpleNamespace(
        config=cfg,
        layers=[lyr],
        get_layer_by_id=lambda lid: lyr if lid == "l1" else None,
    )
    obj = SimpleNamespace(layer_id="l1", line_weight="by_layer", line_style="by_layer")

    assert resolve_layer_color(canvas, lyr) == (0.2, 0.6, 0.8)
    assert resolve_object_color(canvas, obj, (0.0, 0.0, 0.0)) == (0.0, 0.0, 0.0)
    cfg.COLOR_BY_LAYER = True
    assert resolve_object_color(canvas, obj, (0.0, 0.0, 0.0)) == (0.2, 0.6, 0.8)

    assert resolve_line_style(canvas, obj) == "dashdot"
    assert len(dash_pattern_for_style("dashdot", 2.0)) == 4
    assert dash_pattern_for_style("solid", 2.0) == []
    assert len(dash_pattern_for_style("dotted", 1.0)) == 2
    assert len(dash_pattern_for_style("center", 1.0)) == 4

    # Thick weight (3.5px) at scale=2.0 -> 1.75
    assert resolve_stroke_width(canvas, "drafting", 1.0, 2.0, obj=obj) == pytest.approx(1.75)
    # Turning SHOW_LINE_WEIGHTS off collapses to uniform thin weight
    cfg.SHOW_LINE_WEIGHTS = False
    assert resolve_stroke_width(canvas, "drafting", 3.5, 2.0, obj=obj) == pytest.approx(0.5)


def test_settings_schema_and_xml_roundtrip_layer_and_line_meta(tmp_path: Path) -> None:
    assert len(SETTINGS_PAGES) == 6
    for key in (
        "UI_THEME",
        "CANVAS_THEME",
        "RENDER_STYLE_2D",
        "COLOR_BY_LAYER",
        "SHOW_LINE_WEIGHTS",
    ):
        assert key in config.DEFAULT_SETTINGS

    norm = normalize_settings(
        {"UI_THEME": "dark", "RENDER_STYLE_2D": "blueprint", "COLOR_BY_LAYER": True},
        config.DEFAULT_SETTINGS,
    )
    assert norm["UI_THEME"] == "dark"
    assert norm["RENDER_STYLE_2D"] == "blueprint"
    assert norm["COLOR_BY_LAYER"] is True

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    lyr = Layer(
        id="lyr_demo",
        name="Demo",
        color=(0.8, 0.25, 0.15),
        line_weight="heavy",
        line_style="dashed",
    )
    canvas.layers.append(lyr)
    circ = Circle(center=(24.0, 24.0), radius=12.0, layer_id="lyr_demo", line_style="dotted")
    circ.line_weight = "medium"
    canvas.circles.append(circ)

    xml_path = tmp_path / "visual_polish.xml"
    save_project(canvas, 800, 600, str(xml_path))

    reloaded = canvas_area.create_canvas_area(cfg)
    open_project(reloaded, str(xml_path))
    reloaded_lyr = next(ly for ly in reloaded.layers if ly.id == "lyr_demo")
    assert reloaded_lyr.color == pytest.approx((0.8, 0.25, 0.15), abs=0.01)
    assert reloaded_lyr.line_weight == "heavy"
    assert reloaded_lyr.line_style == "dashed"
    assert reloaded.circles[0].line_weight == "medium"


def test_2d_canvas_renders_all_styles_and_dark_mode_distinctly() -> None:
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    open_project(canvas, str(SIMPLE_HOUSE_XML))

    def _render(style: str, ui_theme: str = "light", color_by_layer: bool = False) -> np.ndarray:
        cfg.RENDER_STYLE_2D = style
        cfg.UI_THEME = ui_theme
        cfg.CANVAS_THEME = "auto"
        cfg.COLOR_BY_LAYER = color_by_layer
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
        cr = cairo.Context(surf)
        canvas.on_draw(canvas, cr, 320, 240)
        surf.flush()
        return np.frombuffer(surf.get_data(), dtype=np.uint8).reshape((240, 320, 4)).copy()

    std_img = _render("standard", "light")
    dark_img = _render("standard", "dark")
    bp_img = _render("blueprint", "light")
    sk_img = _render("sketch", "light")
    pr_img = _render("presentation", "light")
    cbl_img = _render("standard", "light", color_by_layer=True)

    assert not np.array_equal(std_img, dark_img)
    assert not np.array_equal(std_img, bp_img)
    assert not np.array_equal(std_img, sk_img)
    assert not np.array_equal(std_img, pr_img)
    assert cbl_img.shape == std_img.shape


def test_layers_panel_identity_bar_menu_and_command_palette() -> None:
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    canvas.save_state = lambda *a, **k: None
    open_project(canvas, str(SIMPLE_HOUSE_XML))

    panel = LayersPanel(canvas)
    panel.color_by_layer_check.set_active(True)
    assert cfg.COLOR_BY_LAYER is True

    pl = Polyline(start=(0.0, 0.0), end=(48.0, 0.0), layer_id=canvas.layers[0].id)
    pl.style = "solid"
    bar = ObjectIdentityBar(canvas)
    bar.set_targets([pl])
    bar.line_style_combo.set_active_id("dashed")
    assert pl.line_style == "dashed"
    assert pl.style == "dashed"
    bar.line_weight_combo.set_active_id("thick")
    assert pl.line_weight == "thick"

    assert "app.toggle_dark_mode" in _menu_actions(file_menu.build_app_menu_model())

    dummy_app = SimpleNamespace(
        canvas=canvas,
        toggle_dark_mode=MagicMock(),
        set_2d_render_style=MagicMock(),
        toggle_color_by_layer=MagicMock(),
        toggle_line_weights=MagicMock(),
    )
    cmds = {c.command_id: c for c in build_command_catalog(dummy_app)}
    for cid in (
        "view.toggle_dark_mode",
        "view.theme.light",
        "view.theme.dark",
        "view.theme.system",
        "view.style_2d.standard",
        "view.style_2d.sketch",
        "view.style_2d.blueprint",
        "view.style_2d.presentation",
        "view.toggle_color_by_layer",
        "view.toggle_line_weights",
    ):
        assert cid in cmds

    cmds["view.toggle_dark_mode"].callback()
    dummy_app.toggle_dark_mode.assert_called_once()
    cmds["view.style_2d.blueprint"].callback()
    dummy_app.set_2d_render_style.assert_called_once_with("blueprint")
    cmds["view.toggle_color_by_layer"].callback()
    dummy_app.toggle_color_by_layer.assert_called_once()
    cmds["view.toggle_line_weights"].callback()
    dummy_app.toggle_line_weights.assert_called_once()


def _walk_widgets(root: Gtk.Widget) -> list[Gtk.Widget]:
    out: list[Gtk.Widget] = []
    stack: list[Gtk.Widget] = [root]
    while stack:
        w = stack.pop()
        out.append(w)
        child = w.get_first_child()
        while child is not None:
            stack.append(child)
            child = child.get_next_sibling()
    return out


def test_layer_style_popover_avoids_nested_color_button_and_closes_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Layer style popover uses close button, Gtk.DropDown, and deferred Gtk.ColorDialog."""
    _require_gtk_display()
    from gi.repository import Gdk, GLib

    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    canvas.save_state = lambda *a, **k: None
    open_project(canvas, str(SIMPLE_HOUSE_XML))

    panel = LayersPanel(canvas)
    layer = canvas.layers[0]
    swatch = Gtk.DrawingArea()
    pop = panel._build_layer_style_popover(layer, swatch)  # noqa: SLF001
    widgets = _walk_widgets(pop.get_child())

    assert pop.get_autohide() is True
    assert not any(isinstance(w, Gtk.ColorButton) for w in widgets)
    assert not any(isinstance(w, Gtk.ComboBoxText) for w in widgets)
    assert sum(isinstance(w, Gtk.DropDown) for w in widgets) == 2

    popdown_calls = 0
    orig_popdown = pop.popdown

    def _track_popdown() -> None:
        nonlocal popdown_calls
        popdown_calls += 1
        orig_popdown()

    monkeypatch.setattr(pop, "popdown", _track_popdown)

    close_btns = [
        w for w in widgets
        if isinstance(w, Gtk.Button) and w.get_icon_name() == "window-close-symbolic"
    ]
    assert len(close_btns) == 1
    close_btns[0].emit("clicked")
    assert popdown_calls == 1

    # Clicking Custom Color... pops down BEFORE launching deferred ColorDialog.
    events: list[str] = []
    monkeypatch.setattr(pop, "popdown", lambda: events.append("popdown"))

    class _FakeColorDialog:
        def set_title(self, _t: str) -> None:
            pass

        def set_with_alpha(self, _v: bool) -> None:
            pass

        def choose_rgba(self, _parent, _rgba, _cancel, cb) -> None:
            events.append("choose_rgba")
            cb(self, "ok")

        def choose_rgba_finish(self, _res: object) -> Gdk.RGBA:
            rgba = Gdk.RGBA()
            rgba.red, rgba.green, rgba.blue, rgba.alpha = 0.2, 0.4, 0.8, 1.0
            return rgba

    monkeypatch.setattr(Gtk, "ColorDialog", _FakeColorDialog)
    custom_btns = [
        w for w in widgets
        if isinstance(w, Gtk.Button) and w.get_label() == "Custom Color..."
    ]
    assert len(custom_btns) == 1
    custom_btns[0].emit("clicked")
    assert events == ["popdown"]

    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)
    assert events == ["popdown", "choose_rgba"]
    assert layer.color == pytest.approx((0.2, 0.4, 0.8))

    # Cancellation leaves layer.color untouched and does not raise.
    class _CancelColorDialog(_FakeColorDialog):
        def choose_rgba_finish(self, _res: object) -> Gdk.RGBA:
            raise GLib.Error("cancelled")

    monkeypatch.setattr(Gtk, "ColorDialog", _CancelColorDialog)
    custom_btns[0].emit("clicked")
    while ctx.pending():
        ctx.iteration(False)
    assert layer.color == pytest.approx((0.2, 0.4, 0.8))

    # refresh_layers() dismisses tracked open popovers before rebuilding rows.
    pop2 = panel._build_layer_style_popover(layer, swatch)  # noqa: SLF001
    pop2_closed = False

    def _close_pop2() -> None:
        nonlocal pop2_closed
        pop2_closed = True

    monkeypatch.setattr(pop2, "popdown", _close_pop2)
    panel.refresh_layers()
    assert pop2_closed is True


def test_dark_mode_ink_lifting_and_label_backing_helpers() -> None:
    from EstiSketch.Canvas.canvas_themes import canvas_accent_blue, canvas_label_bg

    cfg_dark = SimpleNamespace(UI_THEME="dark", CANVAS_THEME="auto", RENDER_STYLE_2D="standard")
    cfg_light = SimpleNamespace(UI_THEME="light", CANVAS_THEME="auto", RENDER_STYLE_2D="standard")
    pal_dark = resolve_canvas_palette(cfg_dark)
    pal_light = resolve_canvas_palette(cfg_light)

    # Near-black lifts to exact palette.ink
    assert adapt_ink_color((0.0, 0.0, 0.0), pal_dark) == pal_dark.ink
    # Dark neutral grays (like Remodel Bathroom's 0.2, 0.2, 0.2 dimensions) lift to legible light gray
    dim_luma = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]  # noqa: E731
    assert dim_luma(adapt_ink_color((0.2, 0.2, 0.2), pal_dark)) > 0.70
    # Dark saturated colors (barn door brown, dark slate blue) lift while preserving hue order
    barn = adapt_ink_color((0.34, 0.20, 0.08), pal_dark)
    assert dim_luma(barn) > 0.45
    assert barn[0] > barn[1] > barn[2]
    slate = adapt_ink_color((0.15, 0.25, 0.35), pal_dark)
    assert dim_luma(slate) > 0.45
    assert slate[2] > slate[1] > slate[0]
    # Bright custom colors stay untouched
    assert adapt_ink_color((0.9, 0.2, 0.2), pal_dark) == (0.9, 0.2, 0.2)
    # Light mode is untouched
    assert adapt_ink_color((0.2, 0.2, 0.2), pal_light) == (0.2, 0.2, 0.2)
    assert adapt_ink_color((0.34, 0.20, 0.08), pal_light) == (0.34, 0.20, 0.08)

    # Label backing & accent blue adapt to theme
    bg_dark = canvas_label_bg(pal_dark, 0.9)
    assert dim_luma(bg_dark[:3]) < 0.20
    assert canvas_label_bg(pal_light, 0.9) == (1.0, 1.0, 1.0, 0.9)
    assert canvas_accent_blue(pal_dark)[2] > canvas_accent_blue(pal_dark)[0]
    assert dim_luma(canvas_accent_blue(pal_dark)) > dim_luma(canvas_accent_blue(pal_light))


def test_dark_mode_annotations_door_stair_room_render_legibly() -> None:
    import cairo
    from EstiSketch.Canvas.canvas_area import CanvasArea
    from EstiSketch.Canvas.door_window_renderer import draw_doors
    from EstiSketch.Canvas.wall_room_renderer import draw_rooms
    from EstiSketch.components import (
        Dimension,
        DimensionChain,
        Door,
        LeaderCallout,
        Room,
        Stair,
        Wall,
    )

    cfg = SimpleNamespace(**{**config.DEFAULT_SETTINGS, "UI_THEME": "dark", "CANVAS_THEME": "dark"})
    canvas = CanvasArea(cfg)
    canvas.zoom = 1.0
    canvas.offset_x = 0.0
    canvas.offset_y = 0.0
    canvas.dimensions = [
        Dimension(
            start=(20.0, 40.0),
            end=(180.0, 40.0),
            offset=-16.0,
            color=(0.2, 0.2, 0.2),
            text_size=10.0,
            layer_id=canvas.active_layer_id,
        )
    ]
    canvas.dimension_chains = [
        DimensionChain(
            points=[(20.0, 100.0), (100.0, 100.0), (180.0, 100.0)],
            offset=-16.0,
            color=(0.2, 0.2, 0.2),
            text_size=10.0,
            layer_id=canvas.active_layer_id,
        )
    ]
    canvas.leader_callouts = [
        LeaderCallout(
            tip=(20.0, 180.0),
            elbow=(60.0, 160.0),
            shoulder=(90.0, 160.0),
            text="Dark Callout",
            color=(0.12, 0.12, 0.12),
            box_border=True,
            text_size=10.0,
            layer_id=canvas.active_layer_id,
        )
    ]
    wall = Wall((20.0, 220.0), (180.0, 220.0), 5.5, 96.0, layer_id=canvas.active_layer_id)
    canvas.wall_sets = [[wall]]
    canvas.doors = [
        (wall, Door("single", 36.0, 80.0, "left", "inswing", layer_id=canvas.active_layer_id), 0.5)
    ]
    canvas.stairs = [
        Stair(start_point=(20.0, 260.0), width=36.0, total_run=100.0, layer_id=canvas.active_layer_id)
    ]
    canvas.rooms = [
        Room(
            [(220.0, 40.0), (340.0, 40.0), (340.0, 140.0), (220.0, 140.0)],
            layer_id=canvas.active_layer_id,
        )
    ]

    w, h = 800, 680
    scale = 2.0
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surf)
    pal = canvas.get_2d_palette()
    cr.set_source_rgb(*pal.bg)
    cr.paint()
    cr.scale(scale, scale)

    canvas.draw_dimensions(cr)
    canvas.draw_dimension_chains(cr)
    canvas.draw_leader_callouts(cr)
    draw_rooms(canvas, cr, scale)
    draw_doors(canvas, cr, scale)
    canvas.draw_stairs(cr)
    surf.flush()

    data = surf.get_data()
    stride = surf.get_stride()

    def px(x: int, y: int) -> tuple[int, int, int]:
        # ARGB32 on little-endian stores B, G, R, A
        off = y * stride + x * 4
        return (data[off + 2], data[off + 1], data[off])

    # Dimension line at model y=24 -> device y=48, x=60..340 must have bright lifted ink pixels
    dim_bright = sum(
        1 for x in range(60, 340) if max(sum(px(x, y)) for y in (47, 48, 49)) > 350
    )
    assert dim_bright > 150, f"dimension line not visible in dark mode (bright px={dim_bright})"

    # Dimension chain line at model y=84 -> device y=168 must have bright ink pixels
    chain_bright = sum(
        1 for x in range(60, 340) if max(sum(px(x, y)) for y in (167, 168, 169)) > 350
    )
    assert chain_bright > 40, f"dimension chain not visible in dark mode (bright px={chain_bright})"

    # Leader callout box around model (96..150, 152..168) -> device (192..300, 304..336)
    white_box_px = sum(
        1 for y in range(304, 336) for x in range(192, 300) if min(px(x, y)) > 235
    )
    assert white_box_px < 100, f"leader callout box is still solid white ({white_box_px} px)"

    # And the callout text inside the box must render crisp bright pixels
    text_bright_px = sum(
        1 for y in range(304, 336) for x in range(184, 340) if sum(px(x, y)) > 350
    )
    assert text_bright_px > 20, f"leader callout text unreadable in dark mode ({text_bright_px})"

    # Stair outline / treads around model y=242 -> device y=484, x=50..230 must have bright ink pixels
    stair_bright = sum(
        1 for x in range(50, 230) if max(sum(px(x, y)) for y in (483, 484, 485)) > 350
    )
    assert stair_bright > 60, f"stair outline unreadable in dark mode ({stair_bright})"
