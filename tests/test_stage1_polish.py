"""Regression tests for Stage 1 pre-launch polish items."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import cairo
import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas import canvas_area  # noqa: E402
from EstiSketch.Canvas.wall_room_renderer import draw_footers  # noqa: E402
from EstiSketch.Dialogs import about_dialog, help_dialog  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.components import (  # noqa: E402
    Layer,
    Level,
    Wall,
    is_ground_floor_level,
    is_layer_on_ground_floor,
)
from EstiSketch.file_menu import build_macos_menubar, create_header_menus  # noqa: E402
from EstiSketch.main import EstimatorApp, format_window_title  # noqa: E402
from EstiSketch.scene_ir import build_scene_ir_from_canvas  # noqa: E402
from EstiSketch.version import (  # noqa: E402
    APP_AUTHORS,
    APP_COPYRIGHT,
    APP_DESCRIPTION,
    WEBSITE_URL,
    __version__,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _require_gtk_display() -> None:
    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")


def _extract_menu_actions(model: Gio.MenuModel) -> list[str]:
    actions: list[str] = []
    for idx in range(model.get_n_items()):
        action_var = model.get_item_attribute_value(idx, "action", None)
        if action_var is not None:
            actions.append(action_var.get_string())
        link_iter = model.iterate_item_links(idx)
        while link_iter.next():
            sub = link_iter.get_value()
            actions.extend(_extract_menu_actions(sub))
    return actions


def test_packaging_and_metadata_descriptions_updated() -> None:
    """Verify packaging/metadata files use the updated 2D/3D drafting description."""
    targets = [
        REPO_ROOT / "pyproject.toml",
        REPO_ROOT / "packaging" / "build_deb.py",
        REPO_ROOT / "packaging" / "estisketch.desktop",
        REPO_ROOT / "conda-recipe" / "meta.yaml",
        REPO_ROOT / "menu" / "estisketch-menu.json",
        REPO_ROOT / "README.md",
    ]
    assert "2D/3D" in APP_DESCRIPTION
    for path in targets:
        text = path.read_text(encoding="utf-8")
        low = text.lower()
        assert "lightweight" not in low, f"Stale 'lightweight' wording in {path.name}"
        assert "floor-plan sketcher" not in low, f"Stale 'floor-plan sketcher' in {path.name}"
        assert "floor plan sketcher" not in low, f"Stale 'floor plan sketcher' in {path.name}"
        assert "2d/3d" in low, f"Expected 2D/3D wording in {path.name}"

    menu_data = json.loads((REPO_ROOT / "menu" / "estisketch-menu.json").read_text(encoding="utf-8"))
    assert "2D/3D" in menu_data["menu_items"][0]["description"]


def test_ground_floor_level_and_layer_helpers() -> None:
    """Ground-floor detection handles single-story, multi-story, raised, and basement plans."""
    assert is_ground_floor_level("", []) is True
    assert is_ground_floor_level("missing", [Level(id="l1", elevation=0.0)]) is True

    lvl1 = Level(id="l1", name="Level 1", elevation=0.0)
    lvl2 = Level(id="l2", name="Level 2", elevation=106.0)
    lvl3 = Level(id="l3", name="Level 3", elevation=212.0)
    levels = [lvl1, lvl2, lvl3]
    assert is_ground_floor_level("l1", levels) is True
    assert is_ground_floor_level("l2", levels) is False
    assert is_ground_floor_level("l3", levels) is False

    # Raised ground floor (e.g. crawlspace/pier house starting at +24")
    raised = [Level(id="g", elevation=24.0), Level(id="u", elevation=130.0)]
    assert is_ground_floor_level("g", raised) is True
    assert is_ground_floor_level("u", raised) is False

    # Basement (-96") + Ground (0") + Second (+106")
    with_basement = [
        Level(id="bsmt", elevation=-96.0),
        Level(id="l1", elevation=0.0),
        Level(id="l2", elevation=106.0),
    ]
    assert is_ground_floor_level("bsmt", with_basement) is True
    assert is_ground_floor_level("l1", with_basement) is True
    assert is_ground_floor_level("l2", with_basement) is False

    layers = [
        Layer(id="lyr_global", level_id=""),
        Layer(id="lyr_1", level_id="l1"),
        Layer(id="lyr_2", level_id="l2"),
    ]
    assert is_layer_on_ground_floor("lyr_global", layers, levels) is True
    assert is_layer_on_ground_floor("lyr_1", layers, levels) is True
    assert is_layer_on_ground_floor("lyr_2", layers, levels) is False


def test_draw_footers_and_scene_ir_restrict_footers_to_ground_floor() -> None:
    """2D rendering and 3D SceneIR must omit footers on non-ground levels."""
    _require_gtk_display()
    cfg = SimpleNamespace(**config.DEFAULT_SETTINGS)
    canvas = canvas_area.create_canvas_area(cfg)
    lvl1 = canvas.levels[0]
    lyr1_id = canvas.active_layer_id
    lvl2 = Level(id="level_2", name="Level 2", elevation=106.0, height=96.0)
    canvas.levels.append(lvl2)
    lyr2 = Layer(id="layer_2", name="Level 2 Plan", level_id=lvl2.id)
    canvas.layers.append(lyr2)

    w1 = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id=lyr1_id)
    w1.footer = True
    w2 = Wall((0.0, 0.0), (120.0, 0.0), 6.0, 96.0, exterior_wall=True, layer_id=lyr2.id)
    w2.footer = True  # simulate legacy/imported upper-level footer flag
    canvas.wall_sets.append([w1])
    canvas.wall_sets.append([w2])

    # Active level = Level 2: neither Level 1 footer (invisible layer) nor Level 2 footer renders.
    canvas.active_level_id = lvl2.id
    canvas.active_layer_id = lyr2.id
    surf_l2 = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr_l2 = cairo.Context(surf_l2)
    draw_footers(canvas, cr_l2)
    assert not any(bytes(surf_l2.get_data()))

    # Active level = Level 1: Level 1 footer renders.
    canvas.active_level_id = lvl1.id
    canvas.active_layer_id = lyr1_id
    surf_l1 = cairo.ImageSurface(cairo.FORMAT_ARGB32, 200, 200)
    cr_l1 = cairo.Context(surf_l1)
    draw_footers(canvas, cr_l1)
    assert any(bytes(surf_l1.get_data()))

    # 3D SceneIR should only emit Footers for Level 1.
    scene = build_scene_ir_from_canvas(canvas)
    assert len(scene.footers) == 1
    assert scene.footers[0].level_id == lvl1.id

    # Properties dock disables adding footers on upper levels while allowing Level 1.
    dock = PropertiesDock(canvas, canvas.config)
    dock.refresh_tabs([{"type": "wall", "object": w1}])
    assert dock.wall_page.footer_check.get_sensitive() is True

    w2.footer = False
    dock.refresh_tabs([{"type": "wall", "object": w2}])
    assert dock.wall_page.footer_check.get_sensitive() is False
    assert dock.wall_page.symbolic_check.get_sensitive() is False
    assert dock.wall_page.footer_left_combo.get_sensitive() is False


def test_format_window_title_variants() -> None:
    """Window title includes active project name, dirty marker, and app name."""
    assert format_window_title("EstiSketch") == "Untitled — EstiSketch"
    assert format_window_title("EstiSketch", is_dirty=True) == "*Untitled — EstiSketch"
    title_esk = format_window_title("EstiSketch", filepath="/tmp/projects/lake_cabin.esk")
    assert title_esk == "lake_cabin — EstiSketch"
    title_xml = format_window_title("EstiSketch", filepath="/tmp/legacy.xml", is_dirty=True)
    assert title_xml == "*legacy — EstiSketch"
    title_sample = format_window_title(
        "EstiSketch", display_name="Demo House 1", is_dirty=False
    )
    assert title_sample == "Demo House 1 — EstiSketch"
    title_both = format_window_title(
        "EstiSketch",
        filepath="/tmp/saved.esk",
        display_name="Ignored Display",
    )
    assert title_both == "saved — EstiSketch"


def test_version_exposed_in_about_help_and_menu() -> None:
    """About dialog, Help Center, and File menu expose the running EstiSketch version."""
    _require_gtk_display()

    sys_info = about_dialog.build_system_information()
    assert __version__ in sys_info
    assert "EstiSketch Version:" in sys_info

    dlg = about_dialog.create_about_dialog(None)
    try:
        assert isinstance(dlg, Gtk.AboutDialog)
        assert dlg.get_program_name() == "EstiSketch"
        assert dlg.get_version() == "1.2.2"
        assert dlg.get_version() == __version__
        assert dlg.get_comments() == APP_DESCRIPTION
        assert dlg.get_authors() == list(APP_AUTHORS)
        assert dlg.get_copyright() == APP_COPYRIGHT
        assert dlg.get_website() == WEBSITE_URL
        assert dlg.get_website_label() == "estisketch.com"
        assert __version__ in (dlg.get_system_information() or "")
    finally:
        dlg.destroy()

    about_calls: list[str] = []
    help_win = help_dialog.create_help_dialog(
        None,
        on_about=lambda: about_calls.append("opened"),
    )
    try:
        assert __version__ in (help_win.get_title() or "")
    finally:
        help_win.destroy()

    menus = create_header_menus(Gtk.Application())
    popover = menus.app_button.get_popover()
    assert isinstance(popover, Gtk.PopoverMenu)
    actions = _extract_menu_actions(popover.get_menu_model())
    assert "app.about" in actions
    assert "app.help" in actions
    assert "app.open_website" in actions
    assert "app.exit" in actions


def test_app_menu_exit_calls_window_close() -> None:
    """Hamburger Exit calls Gtk.Window.close() (not emit('close-request')) or quit()."""
    _require_gtk_display()

    menus = create_header_menus(Gtk.Application())
    popover = menus.app_button.get_popover()
    assert isinstance(popover, Gtk.PopoverMenu)
    assert "app.exit" in _extract_menu_actions(popover.get_menu_model())

    win = Gtk.Window()
    close_requests: list[bool] = []
    win.connect("close-request", lambda _w: (close_requests.append(True), False)[1])
    win.present()
    assert win in Gtk.Window.get_toplevels()
    assert win.get_visible() is True

    quit_calls: list[bool] = []
    fake_app = SimpleNamespace(window=win, quit=lambda: quit_calls.append(True))
    try:
        EstimatorApp.on_exit(fake_app, None, None)  # type: ignore[arg-type]

        ctx = GLib.MainContext.default()
        while ctx.pending():
            ctx.iteration(False)

        assert close_requests == [True]
        assert win not in Gtk.Window.get_toplevels()
        assert win.get_visible() is False
        assert quit_calls == []
    finally:
        win.destroy()

    fake_no_win = SimpleNamespace(window=None, quit=lambda: quit_calls.append(True))
    EstimatorApp.on_exit(fake_no_win, None, None)  # type: ignore[arg-type]
    assert quit_calls == [True]


def test_build_macos_menubar_exposes_quit_and_standard_actions() -> None:
    """Native macOS menubar exposes app.quit and core application actions."""
    menubar = build_macos_menubar()
    actions = _extract_menu_actions(menubar)
    for expected in (
        "app.quit",
        "app.about",
        "app.settings",
        "app.new",
        "app.open",
        "app.save",
        "app.save_as",
        "app.print",
        "app.help",
    ):
        assert expected in actions, f"Missing '{expected}' in macOS menubar"


def test_on_key_pressed_quits_on_ctrl_q_and_macos_cmd_q(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """on_key_pressed triggers on_exit for Ctrl+Q everywhere and Cmd+Q on macOS."""
    from EstiSketch import main as main_mod

    exits: list[bool] = []
    fake_app = SimpleNamespace(
        canvas=SimpleNamespace(tool_mode="pointer"),
        plugin_context=None,
        on_exit=lambda _a, _p: exits.append(True),
    )

    assert (
        EstimatorApp.on_key_pressed(
            fake_app,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            Gdk.KEY_q,
            0,
            Gdk.ModifierType.CONTROL_MASK,
        )
        is True
    )
    assert exits == [True]

    monkeypatch.setattr(main_mod.sys, "platform", "darwin")
    assert (
        EstimatorApp.on_key_pressed(
            fake_app,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            Gdk.KEY_q,
            0,
            Gdk.ModifierType.META_MASK,
        )
        is True
    )
    assert exits == [True, True]


def test_on_exit_dismisses_welcome_panel_before_closing_main_window() -> None:
    """on_exit closes an open visible WelcomePanel before closing the main window."""
    events: list[str] = []
    fake_welcome = SimpleNamespace(
        get_visible=lambda: True,
        close=lambda: events.append("welcome.close"),
    )
    fake_win = SimpleNamespace(close=lambda: events.append("window.close"))
    fake_app = SimpleNamespace(
        _welcome_panel=fake_welcome,
        _command_palette=None,
        window=fake_win,
        quit=lambda: events.append("app.quit"),
    )

    EstimatorApp.on_exit(fake_app, None, None)  # type: ignore[arg-type]
    assert events == ["welcome.close", "window.close"]


def test_main_window_destroyed_closes_secondary_windows_and_quits_once() -> None:
    """_on_main_window_destroyed closes remaining secondary windows and calls quit() once."""
    events: list[str] = []
    fake_main = SimpleNamespace(close=lambda: events.append("main.close"))
    fake_help = SimpleNamespace(
        close=lambda: events.append("help.close"),
        destroy=lambda: events.append("help.destroy"),
    )
    fake_other = SimpleNamespace(
        close=lambda: events.append("other.close"),
        destroy=lambda: events.append("other.destroy"),
    )
    fake_app = SimpleNamespace(
        _shutting_down=False,
        _help_window=fake_help,
        window=fake_main,
        get_windows=lambda: [fake_main, fake_help, fake_other],
        quit=lambda: events.append("app.quit"),
    )
    fake_app._close_secondary_windows = (
        lambda: EstimatorApp._close_secondary_windows(fake_app)  # type: ignore[arg-type]
    )

    EstimatorApp._on_main_window_destroyed(fake_app)  # type: ignore[arg-type]
    EstimatorApp._on_main_window_destroyed(fake_app)  # type: ignore[arg-type]

    assert events == [
        "help.close",
        "help.destroy",
        "other.close",
        "other.destroy",
        "app.quit",
    ]


def test_on_close_request_reuses_existing_unsaved_dialog() -> None:
    """Repeated close/quit requests while dirty present the existing dialog instead of stacking."""
    presented: list[bool] = []
    existing_dlg = SimpleNamespace(
        get_visible=lambda: True,
        present=lambda: presented.append(True),
    )
    fake_app = SimpleNamespace(
        _is_demo_active=lambda: False,
        _close_dialog=existing_dlg,
        is_dirty=True,
        on_window_destroy=lambda _w: None,
    )

    blocked = EstimatorApp.on_close_request(fake_app, None)  # type: ignore[arg-type]
    assert blocked is True
    assert presented == [True]


def test_file_menu_flattens_import_export_submenus_on_macos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """macOS File popover flattens Import/Export sections to avoid nested Quartz submenus."""
    from EstiSketch import file_menu as fm

    def _has_submenu_link(menu: Gio.MenuModel) -> bool:
        for i in range(menu.get_n_items()):
            sub = menu.get_item_link(i, Gio.MENU_LINK_SUBMENU)
            if sub is not None:
                return True
            sec = menu.get_item_link(i, Gio.MENU_LINK_SECTION)
            if sec is not None and _has_submenu_link(sec):
                return True
        return False

    monkeypatch.setattr(fm.sys, "platform", "darwin")
    mac_model = fm.build_file_menu_model()
    assert not _has_submenu_link(mac_model)
    mac_actions = _extract_menu_actions(mac_model)
    for expected in ("app.import_blueprint", "app.import_sh3d", "app.export_glb", "app.render_photo"):
        assert expected in mac_actions

    monkeypatch.setattr(fm.sys, "platform", "linux")
    linux_model = fm.build_file_menu_model()
    assert _has_submenu_link(linux_model)


def test_build_macos_menubar_includes_import_export_and_tools() -> None:
    """Native macOS menubar exposes Import, Export, Tools, and plugin items."""
    from EstiSketch.plugins.api import MenuItemSpec

    plugin_items = [
        MenuItemSpec(
            label="Custom Import...",
            action_name="custom_import",
            callback=lambda *_a: None,
            section="file_import",
        ),
        MenuItemSpec(
            label="Custom Tool...",
            action_name="custom_tool",
            callback=lambda *_a: None,
            section="tools",
        ),
    ]
    menubar = build_macos_menubar(plugin_items=plugin_items)
    actions = _extract_menu_actions(menubar)
    for expected in (
        "app.quit",
        "app.addon_manager",
        "app.import_blueprint",
        "app.export_glb",
        "app.command_palette",
        "app.project_summary",
        "app.settings",
        "app.custom_import",
        "app.custom_tool",
    ):
        assert expected in actions, f"Missing '{expected}' in macOS menubar"


def test_present_child_window_macos_attaches_app_and_clears_transient_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On macOS, present_child_window clears transient_for, attaches app, and re-raises on idle."""
    from EstiSketch.Dialogs import window_utils as wu

    app = Gtk.Application()
    idle_cbs: list[object] = []
    monkeypatch.setattr(wu.GLib, "idle_add", lambda fn: (idle_cbs.append(fn), 1)[1])

    def _make_fake_win(initial_app: object = None, initial_transient: object = None) -> object:
        state = {
            "app": initial_app,
            "transient": initial_transient,
            "modal": None,
            "visible": False,
            "presented": 0,
        }

        def _present() -> None:
            state["presented"] = int(state["presented"]) + 1  # type: ignore[arg-type]

        return SimpleNamespace(
            state=state,
            get_application=lambda: state["app"],
            set_application=lambda a: state.__setitem__("app", a),
            get_transient_for=lambda: state["transient"],
            set_transient_for=lambda p: state.__setitem__("transient", p),
            set_modal=lambda m: state.__setitem__("modal", m),
            get_visible=lambda: bool(state["visible"]),
            set_visible=lambda v: state.__setitem__("visible", bool(v)),
            present=_present,
        )

    parent = _make_fake_win(initial_app=app)
    child_mac = _make_fake_win(initial_transient=parent)
    monkeypatch.setattr(wu.sys, "platform", "darwin")
    wu.present_child_window(child_mac, parent, modal=False)  # type: ignore[arg-type]
    assert child_mac.state["app"] is app
    assert child_mac.state["transient"] is None
    assert child_mac.state["modal"] is False
    assert child_mac.state["visible"] is True
    assert child_mac.state["presented"] == 1
    assert len(idle_cbs) == 1
    assert idle_cbs[0]() is False  # type: ignore[operator]
    assert child_mac.state["presented"] == 2

    child_linux = _make_fake_win()
    monkeypatch.setattr(wu.sys, "platform", "linux")
    wu.present_child_window(child_linux, parent)  # type: ignore[arg-type]
    assert child_linux.state["app"] is app
    assert child_linux.state["transient"] is parent
    assert child_linux.state["presented"] == 1


def test_defer_after_popover_defers_on_macos_and_runs_sync_elsewhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """defer_after_popover runs immediately on Linux and via GLib.idle_add on macOS."""
    from EstiSketch.Dialogs import window_utils as wu

    calls: list[str] = []
    idle_cbs: list[object] = []
    monkeypatch.setattr(wu.GLib, "idle_add", lambda fn: (idle_cbs.append(fn), 1)[1])

    monkeypatch.setattr(wu.sys, "platform", "linux")
    wu.defer_after_popover(lambda v: calls.append(v), "sync")
    assert calls == ["sync"]
    assert idle_cbs == []

    monkeypatch.setattr(wu.sys, "platform", "darwin")
    wu.defer_after_popover(lambda v: calls.append(v), "deferred")
    assert calls == ["sync"]
    assert len(idle_cbs) == 1
    assert idle_cbs[0]() is False  # type: ignore[operator]
    assert calls == ["sync", "deferred"]


def test_context_submenu_swaps_in_place_on_macos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On macOS, right-click submenus swap parent_popover child in place with a Back button."""
    _require_gtk_display()
    from EstiSketch.Canvas import events_selection as es

    monkeypatch.setattr(es.sys, "platform", "darwin")
    canvas = es.CanvasSelectionMixin()
    parent_popover = Gtk.Popover()
    root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    anchor_btn = Gtk.Button(label="Change Door Type \u25b8")
    root_box.append(anchor_btn)
    parent_popover.set_child(root_box)

    picked: list[str] = []

    def _build(close_fn: object) -> list[Gtk.Widget]:
        b = Gtk.Button(label="Single")
        b.connect("clicked", lambda _btn: (picked.append("single"), close_fn()))  # type: ignore[operator]
        return [b]

    res = canvas._present_context_submenu(anchor_btn, parent_popover, "Door Type", _build)
    assert res is None
    sub_box = parent_popover.get_child()
    assert sub_box is not root_box
    back_btn = sub_box.get_first_child()  # type: ignore[union-attr]
    assert isinstance(back_btn, Gtk.Button)
    assert "Back" in (back_btn.get_label() or "")

    back_btn.emit("clicked")
    assert parent_popover.get_child() is root_box


def test_macos_header_menus_use_button_popovers_and_activate_actions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On macOS, header menus use plain Gtk.Popover + Gtk.Button rows that fire GActions."""
    _require_gtk_display()
    from EstiSketch import file_menu as fm
    from EstiSketch.Dialogs import window_utils as wu
    from EstiSketch.plugins.api import MenuItemSpec

    idle_cbs: list[object] = []
    monkeypatch.setattr(wu.GLib, "idle_add", lambda fn: (idle_cbs.append(fn), 1)[1])
    monkeypatch.setattr(fm.sys, "platform", "darwin")
    monkeypatch.setattr(wu.sys, "platform", "darwin")

    app = Gtk.Application()
    app.register(None)
    fired: list[str] = []
    for name in ("new", "save", "settings", "custom_tool", "reloaded_tool"):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", lambda _a, _p, n=name: fired.append(n))
        app.add_action(action)

    plugin_item = MenuItemSpec(
        label="Custom Tool...",
        action_name="custom_tool",
        callback=lambda *_a: None,
        section="tools",
    )
    menus = fm.create_header_menus(app, plugin_items=[plugin_item])

    for btn in (menus.file_button, menus.tools_button, menus.app_button):
        pop = btn.get_popover()
        assert isinstance(pop, Gtk.Popover)
        assert not isinstance(pop, Gtk.PopoverMenu)
        assert isinstance(pop.get_menu_model(), Gio.Menu)  # type: ignore[attr-defined]

    file_pop = menus.file_button.get_popover()
    tools_pop = menus.tools_button.get_popover()
    app_pop = menus.app_button.get_popover()
    file_pop._action_buttons["app.new"].emit("clicked")  # type: ignore[union-attr]
    file_pop._action_buttons["app.save"].emit("clicked")  # type: ignore[union-attr]
    tools_pop._action_buttons["app.custom_tool"].emit("clicked")  # type: ignore[union-attr]
    app_pop._action_buttons["app.settings"].emit("clicked")  # type: ignore[union-attr]

    assert fired == []
    assert len(idle_cbs) == 4
    while idle_cbs:
        cb = idle_cbs.pop(0)
        assert cb() is False  # type: ignore[operator]
    assert fired == ["new", "save", "custom_tool", "settings"]

    reloaded_item = MenuItemSpec(
        label="Reloaded Tool...",
        action_name="reloaded_tool",
        callback=lambda *_a: None,
        section="tools",
    )
    fm.refresh_header_menus(menus, plugin_items=[reloaded_item])
    tools_pop = menus.tools_button.get_popover()
    assert not isinstance(tools_pop, Gtk.PopoverMenu)
    tools_pop._action_buttons["app.reloaded_tool"].emit("clicked")  # type: ignore[union-attr]
    while idle_cbs:
        cb = idle_cbs.pop(0)
        assert cb() is False  # type: ignore[operator]
    assert fired[-1] == "reloaded_tool"

    monkeypatch.setattr(fm.sys, "platform", "linux")
    linux_menus = fm.create_header_menus(app)
    for btn in (linux_menus.file_button, linux_menus.tools_button, linux_menus.app_button):
        assert isinstance(btn.get_popover(), Gtk.PopoverMenu)


def test_file_dialog_retain_and_release_lifecycle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """retain_file_dialog/release_file_dialog hold active dialogs until callbacks finish."""
    from EstiSketch.Dialogs import file_dialogs as fd
    from EstiSketch.Dialogs import window_utils as wu

    wu._ACTIVE_FILE_DIALOGS.clear()
    sentinel = object()
    wu.retain_file_dialog(sentinel)
    assert sentinel in wu._ACTIVE_FILE_DIALOGS
    wu.release_file_dialog(sentinel)
    assert sentinel not in wu._ACTIVE_FILE_DIALOGS
    # Idempotent release
    wu.release_file_dialog(sentinel)

    captured: dict[str, object] = {}

    class _FakeFileDialog:
        def __init__(self, *, should_fail: bool = False) -> None:
            self._should_fail = should_fail

        def set_title(self, _title: str) -> None:
            pass

        def set_modal(self, _modal: bool) -> None:
            pass

        def set_initial_folder(self, _folder: object) -> None:
            pass

        def set_filters(self, _store: object) -> None:
            pass

        def set_default_filter(self, _flt: object) -> None:
            pass

        def open(self, _parent: object, _cancellable: object, cb: object, ud: object) -> None:
            captured["cb"] = cb
            captured["ud"] = ud
            captured["dlg"] = self

        def open_finish(self, _result: object) -> object:
            if self._should_fail:
                raise GLib.Error("cancelled")
            return SimpleNamespace(get_path=lambda: "/tmp/example.esk")

    picked: list[str] = []
    monkeypatch.setattr(fd.Gtk, "FileDialog", SimpleNamespace(new=lambda: _FakeFileDialog()))
    dlg_ok = fd._open_via_native_file_dialog(None, "Open", [], picked.append)
    assert dlg_ok in wu._ACTIVE_FILE_DIALOGS
    captured["cb"](dlg_ok, None, captured["ud"])  # type: ignore[operator]
    assert dlg_ok not in wu._ACTIVE_FILE_DIALOGS
    assert picked == ["/tmp/example.esk"]

    monkeypatch.setattr(
        fd.Gtk,
        "FileDialog",
        SimpleNamespace(new=lambda: _FakeFileDialog(should_fail=True)),
    )
    dlg_err = fd._open_via_native_file_dialog(None, "Open", [], picked.append)
    assert dlg_err in wu._ACTIVE_FILE_DIALOGS
    captured["cb"](dlg_err, None, captured["ud"])  # type: ignore[operator]
    assert dlg_err not in wu._ACTIVE_FILE_DIALOGS
    assert picked == ["/tmp/example.esk"]
