"""Regression tests for the streamlined PropertiesDock, Identity/Quick Actions, and Overview Cards."""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Canvas.canvas_area import CanvasArea  # noqa: E402
from EstiSketch.Dialogs.properties_dock import PropertiesDock  # noqa: E402
from EstiSketch.components import Layer, Room, Wall  # noqa: E402
from EstiSketch.models.building_units import add_building_unit  # noqa: E402
from EstiSketch.plugins import PluginContext, ProjectOverviewCardSpec  # noqa: E402

EXPECTED_TABS = [
    "wall",
    "room",
    "floor_opening",
    "fixture",
    "column",
    "beam",
    "railing",
    "text",
    "dimension",
    "dimension_chain",
    "leader",
    "window",
    "door",
    "circle",
    "arc",
    "polyline",
    "roof",
    "stair",
]


def _make_dock(
    split: int = 1045,
    *,
    overview_cards: tuple[ProjectOverviewCardSpec, ...] = (),
) -> tuple[PropertiesDock, CanvasArea]:
    cfg_dict = config.DEFAULT_SETTINGS.copy()
    cfg_dict["LAYERS_PROPERTIES_SPLIT"] = split
    cfg = SimpleNamespace(**cfg_dict)
    canvas = CanvasArea(cfg)
    dock = PropertiesDock(canvas, cfg, overview_cards=overview_cards)
    return dock, canvas


def test_properties_dock_streamlined_layout_and_clamping() -> None:
    dock, _ = _make_dock(split=1045)

    assert list(dock.tabs.keys()) == EXPECTED_TABS
    # Permanent vertical 18-icon strip is gone: icon_bar contains only toggle_button.
    assert dock.icon_bar.get_first_child() is dock.toggle_button
    assert dock.toggle_button.get_next_sibling() is None
    assert isinstance(dock.tab_scroll, Gtk.ScrolledWindow)
    assert dock.tab_bar.get_orientation() == Gtk.Orientation.HORIZONTAL
    assert dock.tab_bar.get_ancestor(Gtk.ScrolledWindow) is dock.tab_scroll

    # Empty state hides pill switcher, identity bar, quick actions, and Building Units.
    assert dock.tab_scroll.get_visible() is False
    assert dock.identity_bar.get_visible() is False
    assert dock.quick_actions_bar.get_visible() is False
    assert dock.manage_units_btn.get_visible() is False
    assert dock.unit_assign_bar.get_visible() is False
    assert dock.selection_header_label.get_text() == "Project Overview"

    for name, btn in dock.tabs.items():
        assert btn.get_visible() is False, f"Inactive pill '{name}' should be hidden"
        assert btn.get_sensitive() is False

    assert dock.content_paned.get_position() <= 450
    min_h, _ = dock.measure(Gtk.Orientation.VERTICAL, -1)[:2]
    assert min_h < 650, f"PropertiesDock min height inflated to {min_h}px"
    icon_bar_min_w, _ = dock.icon_bar.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]
    assert icon_bar_min_w <= 48, f"icon_bar min width too wide: {icon_bar_min_w}px"


def test_properties_dock_single_vs_mixed_selection_header_and_pill_switcher() -> None:
    dock, canvas = _make_dock(split=1045)
    wall = Wall(start=(0, 0), end=(120, 0), width=5.5, height=96.0, identifier="w-test-1")
    wall2 = Wall(start=(120, 0), end=(240, 0), width=5.5, height=96.0, identifier="w-test-2")
    room = Room([(0, 0), (120, 0), (120, 120), (0, 120)], identifier="r-test-1")
    canvas.wall_sets = [[wall, wall2]]
    canvas.rooms = [room]

    # Single-type selection: clean header, pill switcher remains hidden.
    canvas.selected_items = [{"type": "wall", "object": wall}]
    dock.refresh_tabs(canvas.selected_items)
    assert dock.selection_header_label.get_text() == "Wall"
    assert dock.tab_scroll.get_visible() is False
    assert dock.tabs["wall"].get_sensitive() is True
    assert dock.tabs["wall"].get_active() is True
    assert dock.stack.get_visible_child_name() == "wall"

    # Multiple objects of same type: pluralized header, pill switcher still hidden.
    canvas.selected_items = [
        {"type": "wall", "object": wall},
        {"type": "wall", "object": wall2},
    ]
    dock.refresh_tabs(canvas.selected_items)
    assert dock.selection_header_label.get_text() == "2 Walls"
    assert dock.tab_scroll.get_visible() is False

    # Mixed-type selection: compact horizontal pill switcher appears for active types only.
    canvas.selected_items = [
        {"type": "wall", "object": wall},
        {"type": "room", "object": room},
    ]
    dock.refresh_tabs(canvas.selected_items)
    assert dock.selection_header_label.get_text() == "2 Objects"
    assert dock.tab_scroll.get_visible() is True
    assert dock.tabs["wall"].get_visible() is True
    assert dock.tabs["room"].get_visible() is True
    assert dock.tabs["door"].get_visible() is False

    # Clicking the Room pill switches the visible inspector stack page.
    dock.tabs["room"].set_active(True)
    assert dock.stack.get_visible_child_name() == "room"

    # Clearing selection returns cleanly to empty state.
    canvas.selected_items = []
    dock.refresh_tabs([])
    assert dock.tabs["wall"].get_sensitive() is False
    assert dock.tab_scroll.get_visible() is False
    assert dock.stack.get_visible_child_name() == "empty"
    assert dock.selection_header_label.get_text() == "Project Overview"


def test_properties_dock_inline_identity_name_notes_and_layer() -> None:
    dock, canvas = _make_dock()
    lid_1 = canvas.active_layer_id
    second_layer = Layer(id="layer-framing", name="Framing", level_id="")
    canvas.layers.append(second_layer)

    wall = Wall(
        start=(0, 0),
        end=(120, 0),
        width=5.5,
        height=96.0,
        identifier="w-meta-1",
        layer_id=lid_1,
    )
    canvas.wall_sets = [[wall]]
    canvas.selected_items = [{"type": "wall", "object": wall}]
    dock.refresh_tabs(canvas.selected_items)

    assert dock.identity_bar.get_visible() is True
    assert dock.identity_bar.layer_combo.get_active_id() == lid_1

    # Inline Name + Notes commit updates object metadata.
    dock.identity_bar.name_entry.set_text("North Exterior Wall")
    dock.identity_bar.notes_entry.set_text("2x6 @ 16\" OC with R-21 batt")
    assert dock.identity_bar.commit_text_edits() is True
    assert wall.custom_name == "North Exterior Wall"
    assert wall.comment == "2x6 @ 16\" OC with R-21 batt"

    # Inline Layer switch moves the object cleanly.
    dock.identity_bar.layer_combo.set_active_id("layer-framing")
    assert wall.layer_id == "layer-framing"

    # Locked object disables inline identity controls.
    wall.locked = True
    dock.refresh_tabs(canvas.selected_items)
    assert dock.identity_bar.name_entry.get_sensitive() is False
    assert dock.identity_bar.notes_entry.get_sensitive() is False
    assert dock.identity_bar.layer_combo.get_sensitive() is False


def test_properties_dock_quick_actions_row_and_building_units_visibility() -> None:
    dock, canvas = _make_dock()
    wall = Wall(start=(0, 0), end=(120, 0), width=5.5, height=96.0, identifier="w-qa-1")
    canvas.wall_sets = [[wall]]
    canvas.selected_items = [{"type": "wall", "object": wall}]

    # Single-family project (no building_units): Building Units UI stays hidden.
    dock.refresh_tabs(canvas.selected_items)
    assert dock.manage_units_btn.get_visible() is False
    assert dock.unit_assign_bar.get_visible() is False

    # Quick Actions row exposes contextual wall actions (e.g. Split Wall, Curve).
    assert dock.quick_actions_bar.get_visible() is True
    assert "wall.split" in dock.quick_actions_bar.action_buttons
    assert "wall.to_curved" in dock.quick_actions_bar.action_buttons

    # Clicking Split Wall executes the contextual action and updates the model.
    dock.quick_actions_bar.action_buttons["wall.split"].emit("clicked")
    assert len(canvas.wall_sets[0]) == 2

    # Adding a multi-family unit reveals Building Units... header button and selector.
    add_building_unit(canvas.building_units, "Unit A")
    canvas.selected_items = [{"type": "wall", "object": canvas.wall_sets[0][0]}]
    canvas.emit("content-changed")
    assert dock.manage_units_btn.get_visible() is True
    assert dock.unit_assign_bar.get_visible() is True


def test_properties_dock_plugin_overview_card_slot_and_hot_reload() -> None:
    ctx = PluginContext()
    edit_clicked = MagicMock()
    framing_state = {"label": "Stick-Frame • Trusses • Vaulted"}

    low_card = ProjectOverviewCardSpec(
        card_id="plugin.secondary",
        title="Secondary Info",
        get_summary=lambda _c: "Low priority card",
        priority=1,
    )
    pro_card = ProjectOverviewCardSpec(
        card_id="pro.project_framing",
        title="Project Framing",
        get_summary=lambda _c: framing_state["label"],
        get_detail=lambda _c: "Active build specification for takeoffs & 3D framing",
        get_badge=lambda _c: "Pro",
        action_label="Edit Build Specs...",
        on_action=edit_clicked,
        priority=10,
    )
    hidden_card = ProjectOverviewCardSpec(
        card_id="plugin.hidden",
        title="Hidden",
        get_summary=lambda _c: "Should not appear",
        is_visible=lambda _c: False,
        priority=20,
    )
    broken_card = ProjectOverviewCardSpec(
        card_id="plugin.broken",
        title="Broken",
        get_summary=lambda _c: (_ for _ in ()).throw(RuntimeError("card failure")),
        priority=15,
    )
    ctx.register_overview_card(low_card)
    ctx.register_overview_card(pro_card)
    ctx.register_overview_card(hidden_card)

    assert [c.card_id for c in ctx.sorted_overview_cards()] == [
        "plugin.hidden",
        "pro.project_framing",
        "plugin.secondary",
    ]

    # No cards -> empty-state slot stays hidden.
    dock, canvas = _make_dock()
    assert dock.overview_cards_box.get_visible() is False

    # Hot-loading overview cards renders visible ones in priority order with 1-click button.
    dock.set_overview_cards(ctx.sorted_overview_cards())
    assert dock.overview_cards_box.get_visible() is True
    assert list(dock.overview_cards_box.card_widgets.keys()) == [
        "pro.project_framing",
        "plugin.secondary",
    ]
    summary_lbl = dock.overview_cards_box.summary_labels["pro.project_framing"]
    assert summary_lbl.get_text() == "Stick-Frame • Trusses • Vaulted"

    dock.overview_cards_box.action_buttons["pro.project_framing"].emit("clicked")
    edit_clicked.assert_called_once()

    # Canvas content-changed refreshes card text live.
    framing_state["label"] = "Post-Frame • 6x6 PT • Direct-Burial"
    canvas.emit("content-changed")
    refreshed_lbl = dock.overview_cards_box.summary_labels["pro.project_framing"]
    assert refreshed_lbl.get_text() == "Post-Frame • 6x6 PT • Direct-Burial"

    # Faulty card warns without breaking valid cards.
    with pytest.warns(UserWarning, match="plugin.broken"):
        dock.set_overview_cards([broken_card, pro_card])
    assert list(dock.overview_cards_box.card_widgets.keys()) == ["pro.project_framing"]


def test_overview_card_selector_dropdown_renders_and_fires_callback() -> None:
    """ProjectOverviewCardSpec selector dropdown renders initial choice and fires callback."""
    selected = {"id": "house"}
    calls: list[str] = []

    def _on_select(opt_id: str) -> None:
        calls.append(opt_id)
        selected["id"] = opt_id
        dock.refresh_overview_cards()

    card = ProjectOverviewCardSpec(
        card_id="pro.project_framing",
        title="Project Framing",
        get_summary=lambda _c: f"Active: {selected['id']}",
        selector_label="Preset:",
        get_selector_options=lambda _c: [("house", "Standard House"), ("shed", "Backyard Shed")],
        get_selected_option=lambda _c: selected["id"],
        on_select_option=_on_select,
    )
    dock, _canvas = _make_dock(overview_cards=[card])
    dd = dock.overview_cards_box.selector_dropdowns["pro.project_framing"]
    assert dd.get_selected() == 0
    assert calls == []

    dd.set_selected(1)
    assert calls == ["shed"]
    assert dock.overview_cards_box.summary_labels["pro.project_framing"].get_text() == (
        "Active: shed"
    )
