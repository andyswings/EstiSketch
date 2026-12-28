"""Tests for the headless Guided Tour core, integrations, and GTK4 overlay."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from EstiSketch import config as app_config
from EstiSketch.file_menu import build_app_menu_model, build_macos_menubar
from EstiSketch.guided_tour import (
    GUIDED_TOUR_STEPS,
    GuidedTourController,
    Rect,
    TourSnapshot,
    compute_callout_geometry,
    should_auto_start_tour,
    snapshot_from_workspace,
)
from EstiSketch.settings_schema import iter_setting_fields
from EstiSketch.ui.command_registry import build_command_catalog, filter_commands


def _menu_actions(menu: object) -> list[str]:
    """Collect all ``action`` strings recursively from a ``Gio.Menu``."""
    actions: list[str] = []
    n_items = menu.get_n_items()  # type: ignore[attr-defined]
    for idx in range(n_items):
        act = menu.get_item_attribute_value(idx, "action", None)  # type: ignore[attr-defined]
        if act is not None:
            actions.append(act.get_string())
        for link_name in ("section", "submenu"):
            sub = menu.get_item_link(idx, link_name)  # type: ignore[attr-defined]
            if sub is not None:
                actions.extend(_menu_actions(sub))
    return actions


def test_guided_tour_steps_definition() -> None:
    assert len(GUIDED_TOUR_STEPS) == 8
    ids = [step.step_id for step in GUIDED_TOUR_STEPS]
    assert len(set(ids)) == 8
    for step in GUIDED_TOUR_STEPS:
        assert step.title.strip()
        assert step.body.strip()
        assert step.target_key.strip()
        assert step.preferred_side in ("bottom", "top", "left", "right", "center")
    goals = [step.try_it_goal for step in GUIDED_TOUR_STEPS if step.try_it_goal]
    assert goals == [
        "wall_drawn",
        "room_drawn",
        "opening_placed",
        "item_selected",
        "view_3d_entered",
    ]


def test_controller_flow_and_try_it_goals() -> None:
    ctrl = GuidedTourController()
    base = TourSnapshot(wall_count=0, room_count=0, door_count=0, window_count=0)

    first = ctrl.start(base)
    assert ctrl.active is True
    assert first.step_id == "welcome_canvas"
    assert ctrl.is_first_step is True
    assert ctrl.is_last_step is False

    # Step 2: wall_drawn
    step = ctrl.next_step(base)
    assert step is not None and step.step_id == "draw_walls"
    assert ctrl.evaluate_progress(base) is False
    with_wall = TourSnapshot(wall_count=1)
    assert ctrl.evaluate_progress(with_wall) is True
    assert ctrl.is_current_goal_completed() is True
    # Does not auto-advance
    assert ctrl.current_step.step_id == "draw_walls"

    # Step 3: room_drawn
    step = ctrl.next_step(with_wall)
    assert step is not None and step.step_id == "draw_rooms"
    assert ctrl.evaluate_progress(with_wall) is False
    with_room = TourSnapshot(wall_count=1, room_count=1)
    assert ctrl.evaluate_progress(with_room) is True

    # Step 4: opening_placed (door or window counts)
    step = ctrl.next_step(with_room)
    assert step is not None and step.step_id == "doors_windows"
    assert ctrl.evaluate_progress(with_room) is False
    with_win = TourSnapshot(wall_count=1, room_count=1, window_count=1)
    assert ctrl.evaluate_progress(with_win) is True

    # Going Back remembers completed goal for wall_drawn
    ctrl.prev_step(with_win)
    ctrl.prev_step(with_win)
    assert ctrl.current_step.step_id == "draw_walls"
    assert ctrl.is_current_goal_completed() is True

    # Step forward to Step 5 (informational) & Step 6 (item_selected)
    ctrl.next_step(with_win)
    ctrl.next_step(with_win)
    step5 = ctrl.next_step(with_win)
    assert step5 is not None and step5.step_id == "more_tools"
    assert ctrl.evaluate_progress(with_win) is False

    step6 = ctrl.next_step(with_win)
    assert step6 is not None and step6.step_id == "properties_layers"
    assert ctrl.evaluate_progress(with_win) is False
    with_sel = TourSnapshot(wall_count=1, room_count=1, window_count=1, selected_count=1)
    assert ctrl.evaluate_progress(with_sel) is True

    # Step 7: view_3d_entered
    step7 = ctrl.next_step(with_sel)
    assert step7 is not None and step7.step_id == "preview_3d"
    assert ctrl.evaluate_progress(with_sel) is False
    in_split = TourSnapshot(wall_count=1, room_count=1, window_count=1, view_mode="split")
    assert ctrl.evaluate_progress(in_split) is True

    # Step 8: final step & finish
    step8 = ctrl.next_step(in_split)
    assert step8 is not None and step8.step_id == "save_units_help"
    assert ctrl.is_last_step is True
    assert ctrl.next_step(in_split) is None
    assert ctrl.finish() is True
    assert ctrl.active is False

    # Restart always starts fresh from Step 1 with goals cleared
    restarted = ctrl.start(base)
    assert restarted.step_id == "welcome_canvas"
    assert ctrl.completed_goals == set()
    assert ctrl.skip() is True
    assert ctrl.active is False


def test_snapshot_from_workspace() -> None:
    canvas = SimpleNamespace(
        wall_sets=[[object(), object()], [object()]],
        rooms=[object()],
        doors=[object()],
        windows=[object(), object()],
        selected_items=[object()],
    )
    snap = snapshot_from_workspace(canvas, view_mode="3D")
    assert snap == TourSnapshot(
        wall_count=3,
        room_count=1,
        door_count=1,
        window_count=2,
        selected_count=1,
        view_mode="3d",
    )


def test_should_auto_start_tour_outcomes() -> None:
    for outcome in ("closed", "new_plan", "sample", "no_welcome"):
        assert should_auto_start_tour(True, outcome) is True
        assert should_auto_start_tour(False, outcome) is False

    for outcome in (
        "open_file",
        "open_recent",
        "import_blueprint",
        "import_sh3d",
        "guided_tour",
        "video_tutorials",
        "help_center",
        "about",
        "website",
    ):
        assert should_auto_start_tour(True, outcome) is False


def test_compute_callout_geometry_centering_flipping_and_clamping() -> None:
    # Center mode / missing target -> no arrow, centered inside window
    centered = compute_callout_geometry(1200, 800, None, 360, 220, "center")
    assert centered.arrow_side == "none"
    assert 12.0 <= centered.card_x <= 1200 - 360 - 12.0
    assert 12.0 <= centered.card_y <= 800 - 220 - 12.0

    # Preferred bottom fits under toolbar button
    toolbar_btn = Rect(x=180, y=50, width=40, height=40)
    below = compute_callout_geometry(1200, 800, toolbar_btn, 360, 220, "bottom")
    assert below.arrow_side == "top"
    assert below.card_y >= toolbar_btn.bottom
    assert 20.0 <= below.arrow_offset <= 340.0

    # Near bottom edge -> flips above target
    bottom_target = Rect(x=400, y=730, width=60, height=40)
    flipped_up = compute_callout_geometry(1200, 800, bottom_target, 360, 220, "bottom")
    assert flipped_up.arrow_side == "bottom"
    assert flipped_up.card_y + 220 <= bottom_target.y

    # Right dock -> sits to the left with arrow pointing right
    dock = Rect(x=900, y=100, width=290, height=620)
    left_of_dock = compute_callout_geometry(1200, 800, dock, 360, 220, "left")
    assert left_of_dock.arrow_side == "right"
    assert left_of_dock.card_x + 360 <= dock.x

    # Left edge flips right when left overflows
    left_edge = Rect(x=4, y=300, width=40, height=40)
    flipped_right = compute_callout_geometry(1200, 800, left_edge, 360, 220, "left")
    assert flipped_right.arrow_side == "left"
    assert flipped_right.card_x >= left_edge.right


def test_settings_menus_and_command_palette_integration() -> None:
    assert app_config.DEFAULT_SETTINGS["SHOW_GUIDED_TOUR_ON_STARTUP"] is True
    schema_keys = {field.key for field in iter_setting_fields()}
    assert "SHOW_GUIDED_TOUR_ON_STARTUP" in schema_keys

    assert "app.guided_tour" in _menu_actions(build_app_menu_model())
    assert "app.guided_tour" in _menu_actions(build_macos_menubar())

    launched: list[bool] = []
    fake_app = SimpleNamespace(on_guided_tour_clicked=lambda: launched.append(True))
    catalog = build_command_catalog(fake_app)
    cmd = next((c for c in catalog if c.command_id == "help.guided_tour"), None)
    assert cmd is not None
    assert cmd.category == "Help"

    for query in ("guided tour", "tutorial", "first run"):
        matches = filter_commands(catalog, query)
        assert any(m.command.command_id == "help.guided_tour" for m in matches)

    cmd.callback()
    assert launched == [True]


def test_gtk_guided_tour_overlay_and_welcome_button() -> None:
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, GObject, Gtk

    if not Gtk.init_check():
        pytest.skip("GTK4 display not available")

    from EstiSketch.Dialogs.welcome_panel import WelcomePanel
    from EstiSketch.ui.guided_tour_overlay import GuidedTourOverlay

    class _FakeCanvas(Gtk.DrawingArea):
        __gsignals__ = {
            "content-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
            "selection-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        }

        def __init__(self) -> None:
            super().__init__()
            self.wall_sets: list[list[object]] = []
            self.rooms: list[object] = []
            self.doors: list[object] = []
            self.windows: list[object] = []
            self.selected_items: list[object] = []

    win = Gtk.Window()
    win.set_default_size(1100, 740)
    overlay = Gtk.Overlay()
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    canvas = _FakeCanvas()
    canvas.set_hexpand(True)
    canvas.set_vexpand(True)
    target_btn = Gtk.Button(label="Wall")
    root.append(target_btn)
    root.append(canvas)
    overlay.set_child(root)
    win.set_child(overlay)

    helpers: list[str] = []
    outcomes: list[str] = []
    tour = GuidedTourOverlay(
        overlay,
        canvas=canvas,
        resolve_target=lambda k: canvas if k == "canvas" else target_btn,
        on_helper_action=helpers.append,
        on_complete=lambda: outcomes.append("complete"),
        on_skip=lambda: outcomes.append("skip"),
        on_open_sample=lambda: outcomes.append("sample"),
        on_video_tutorials=lambda: outcomes.append("video"),
    )
    assert tour.highlight_area.get_can_target() is False
    assert tour.highlight_area.get_visible() is False

    win.present()
    ctx = GLib.MainContext.default()
    for _ in range(10):
        ctx.iteration(False)

    # Start -> Step 1 -> Step 2 (wall_drawn)
    tour.start()
    assert tour.card.get_visible() is True
    assert tour.step_pill.get_text() == "Step 1 of 8"
    tour.next_btn.emit("clicked")
    assert tour.step_pill.get_text() == "Step 2 of 8"
    tour.helper_btn.emit("clicked")
    assert helpers == ["tool:draw_walls"]
    assert "Try it:" in tour.try_lbl.get_text()

    canvas.wall_sets.append([object()])
    canvas.emit("content-changed")
    assert tour.try_lbl.get_text().startswith("\u2713")

    # Step through to Step 6 (item_selected) and Step 7 (view_3d_entered)
    while tour.controller.current_step.step_id != "properties_layers":
        tour.next_step()
    canvas.selected_items.append(object())
    canvas.emit("selection-changed")
    assert tour.try_lbl.get_text().startswith("\u2713")

    tour.next_step()
    assert tour.controller.current_step.step_id == "preview_3d"
    tour.notify_view_mode("3d")
    assert tour.try_lbl.get_text().startswith("\u2713")

    # Back button works and Next reaches Step 8 -> finish
    tour.back_btn.emit("clicked")
    assert tour.controller.current_step.step_id == "properties_layers"
    tour.next_step()
    tour.next_step()
    assert tour.controller.is_last_step is True
    assert tour.next_btn.get_label() == "Start Drawing"
    tour.next_btn.emit("clicked")
    assert outcomes == ["complete"]
    assert tour.card.get_visible() is False

    # Restart and skip
    tour.start()
    assert tour.step_pill.get_text() == "Step 1 of 8"
    tour.skip_btn.emit("clicked")
    assert outcomes == ["complete", "skip"]

    tour.cleanup()
    win.destroy()
    for _ in range(5):
        ctx.iteration(False)

    # WelcomePanel exposes Guided Tour button and sets dismiss_reason before close
    tour_clicks: list[bool] = []
    wp = WelcomePanel(on_guided_tour=lambda: tour_clicks.append(True))
    assert wp.dismiss_reason == "closed"
    wp._guided_tour_btn.emit("clicked")
    for _ in range(10):
        ctx.iteration(False)
    assert wp.dismiss_reason == "guided_tour"
    assert tour_clicks == [True]
    wp.destroy()
    for _ in range(5):
        ctx.iteration(False)
