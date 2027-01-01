"""Streamlined PropertiesDock container and backwards-compatible widget re-exports."""

from __future__ import annotations

import os

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, GObject, Gtk  # noqa: E402

from ..geometry.room_holes import (  # noqa: E402
    polygon_area,
)
from ..measurement_utils import (  # noqa: E402
    format_area_sqft,
)
from ..models.building_units import assign_unit, unit_id_of  # noqa: E402
from ..ui.icons import create_ui_icon, ensure_icon_theme_registered  # noqa: E402
from .building_units_dialog import show_building_units_dialog  # noqa: E402
from .layers_panel import LayersPanel  # noqa: E402
from .properties_beam import BeamPropertiesWidget  # noqa: E402
from .properties_chrome import (  # noqa: E402
    ObjectIdentityBar,
    ObjectQuickActionsBar,
    ProjectOverviewCardsBox,
    _notify_canvas_changed,
    ensure_properties_chrome_css,
)
from .properties_column import ColumnPropertiesWidget  # noqa: E402
from .properties_constraints import ConstraintsPropertiesSection  # noqa: E402
from .properties_railing import RailingPropertiesWidget  # noqa: E402
from .properties_stair import StairPropertiesWidget  # noqa: E402
from .summary_panel import BasicSummaryPanel  # noqa: E402

from .properties_annotations import (  # noqa: E402
    DimensionChainPropertiesWidget,
    DimensionPropertiesWidget,
    LeaderCalloutPropertiesWidget,
    TextPropertiesWidget,
)
from .properties_fixture import FixturePropertiesWidget  # noqa: E402
from .properties_group import GroupPropertiesWidget  # noqa: E402
from .properties_openings import (  # noqa: E402
    DoorPropertiesWidget,
    WindowPropertiesWidget,
)
from .properties_roof import (  # noqa: E402
    RoofLinePropertiesWidget,
    RoofPropertiesWidget,
)
from .properties_room import (  # noqa: E402
    FloorOpeningPropertiesWidget,
    RoomPropertiesWidget,
)
from .properties_shapes import (  # noqa: E402
    ArcPropertiesWidget,
    CirclePropertiesWidget,
    PolylinePropertiesWidget,
)
from .properties_wall import WallPropertiesWidget  # noqa: E402

__all__ = [
    "ArcPropertiesWidget",
    "CirclePropertiesWidget",
    "DimensionChainPropertiesWidget",
    "DimensionPropertiesWidget",
    "DoorPropertiesWidget",
    "FixturePropertiesWidget",
    "FloorOpeningPropertiesWidget",
    "GroupPropertiesWidget",
    "LeaderCalloutPropertiesWidget",
    "PolylinePropertiesWidget",
    "PropertiesDock",
    "RoofLinePropertiesWidget",
    "RoofPropertiesWidget",
    "RoomPropertiesWidget",
    "TextPropertiesWidget",
    "WallPropertiesWidget",
    "WindowPropertiesWidget",
    "_notify_canvas_changed",
]


class PropertiesDock(Gtk.Box):

    __gsignals__ = {
        'sidebar-toggled': (GObject.SignalFlags.RUN_FIRST, None, (bool,)),
    }

    _TYPE_LABELS: dict[str, tuple[str, str]] = {
        "wall": ("Wall", "Walls"),
        "room": ("Room", "Rooms"),
        "floor_opening": ("Opening", "Openings"),
        "fixture": ("Fixture", "Fixtures"),
        "column": ("Column", "Columns"),
        "beam": ("Beam", "Beams"),
        "railing": ("Railing", "Railings"),
        "text": ("Text", "Texts"),
        "dimension": ("Dimension", "Dimensions"),
        "dimension_chain": ("Dim Chain", "Dim Chains"),
        "leader": ("Leader", "Leaders"),
        "window": ("Window", "Windows"),
        "door": ("Door", "Doors"),
        "circle": ("Circle", "Circles"),
        "arc": ("Arc", "Arcs"),
        "polyline": ("Polyline", "Polylines"),
        "roof": ("Roof", "Roofs"),
        "stair": ("Stair", "Stairs"),
    }

    def __init__(
        self,
        canvas,
        config=None,
        *,
        overview_cards=(),
        on_activate_tool=None,
    ):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL)

        self.canvas = canvas
        self.config = config
        self._on_activate_tool = on_activate_tool

        display = self.get_display() or Gdk.Display.get_default()
        ensure_properties_chrome_css(display)
        ensure_icon_theme_registered(display)

        def _on_dock_realize(widget: Gtk.Widget) -> None:
            realized_display = widget.get_display()
            ensure_properties_chrome_css(realized_display)
            ensure_icon_theme_registered(realized_display)

        self.connect("realize", _on_dock_realize)

        # Kept for internal signature compatibility with _register_tab_pill/_make_tab_button.
        icon_dir = os.path.join(
            os.path.dirname(
                os.path.dirname(__file__)),
            "Icons")

        # Slim collapse/expand rail (toggle button only — no permanent 18-icon strip)
        self.icon_bar = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.icon_bar.set_margin_top(6)
        self.icon_bar.set_size_request(32, -1)
        self.icon_bar.set_vexpand(True)
        self.append(self.icon_bar)

        # Add toggle button at the top
        self.toggle_button = Gtk.Button()
        self.toggle_button.add_css_class("flat")
        self.toggle_open_image = create_ui_icon("right_panel_open", pixel_size=20)
        self.toggle_close_image = create_ui_icon("right_panel_close", pixel_size=20)
        self.toggle_button.set_child(self.toggle_open_image)
        self.toggle_button.set_tooltip_text("Toggle Sidebar")
        self.toggle_button.connect('clicked', self._on_toggle_sidebar)
        self.icon_bar.append(self.toggle_button)

        # ─── Main Content Area (Paned for resizable split) ───
        self.content_paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        self.content_paned.set_size_request(280, -1)
        self.content_paned.set_wide_handle(True)
        self.append(self.content_paned)

        # ─── Layers & Objects Section (Top) ───
        layers_frame = Gtk.Frame(label="Layers & Objects")
        layers_frame.set_vexpand(True)
        self.layers_page = LayersPanel(canvas)

        layers_scroll = Gtk.ScrolledWindow()
        layers_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        layers_scroll.set_child(self.layers_page)
        layers_frame.set_child(layers_scroll)

        self.content_paned.set_start_child(layers_frame)
        self.content_paned.set_resize_start_child(True)
        self.content_paned.set_shrink_start_child(False)

        # ─── Properties Section (Bottom) ───
        properties_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        properties_box.set_vexpand(True)

        # Clean selection header
        properties_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        properties_header.set_margin_start(6)
        properties_header.set_margin_end(4)
        properties_header.set_margin_top(6)
        properties_header.set_margin_bottom(4)

        self.selection_header_label = Gtk.Label(label="Project Overview")
        self.selection_header_label.add_css_class("props-selection-header")
        self.selection_header_label.set_xalign(0.0)
        self.selection_header_label.set_hexpand(True)
        properties_header.append(self.selection_header_label)

        self.manage_units_btn = Gtk.Button(label="Building Units...")
        self.manage_units_btn.add_css_class("flat")
        self.manage_units_btn.set_tooltip_text(
            "Manage multi-family building units / apartments (1–4). "
            "Change measurement units (imperial/metric) in Settings."
        )
        self.manage_units_btn.connect("clicked", self._on_manage_units_clicked)
        self.manage_units_btn.set_visible(False)
        properties_header.append(self.manage_units_btn)

        properties_box.append(properties_header)

        # Compact horizontal pill switcher — shown ONLY on mixed-type selections
        self.tab_scroll = Gtk.ScrolledWindow()
        self.tab_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.tab_scroll.set_propagate_natural_height(True)
        self.tab_scroll.set_margin_start(4)
        self.tab_scroll.set_margin_end(4)
        self.tab_scroll.set_margin_bottom(4)
        self.tab_scroll.set_visible(False)
        self.type_switcher_scroll = self.tab_scroll

        self.tab_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.tab_scroll.set_child(self.tab_bar)
        self.type_switcher_bar = self.tab_bar
        properties_box.append(self.tab_scroll)

        # Scrollable inspector body: Quick Actions + Inline Identity + Unit bar + Page Stack
        props_inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        props_inner.set_hexpand(True)
        props_inner.set_vexpand(True)

        self.quick_actions_bar = ObjectQuickActionsBar(
            canvas,
            on_activate_tool=self._on_activate_tool,
            on_after_action=self._on_quick_action_executed,
        )
        props_inner.append(self.quick_actions_bar)

        self.identity_bar = ObjectIdentityBar(
            canvas,
            on_mutated=self._on_identity_mutated,
        )
        props_inner.append(self.identity_bar)

        self.constraints_section = ConstraintsPropertiesSection(canvas)
        props_inner.append(self.constraints_section)

        self.unit_assign_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.unit_assign_bar.set_margin_start(6)
        self.unit_assign_bar.set_margin_end(6)
        self.unit_assign_bar.set_margin_bottom(4)
        unit_lbl = Gtk.Label(label="Building unit:")
        unit_lbl.set_xalign(0.0)
        unit_lbl.add_css_class("dim-label")
        self.unit_assign_bar.append(unit_lbl)

        self._block_unit_updates = False
        self.unit_assign_combo = Gtk.ComboBoxText()
        self.unit_assign_combo.set_hexpand(True)
        self.unit_assign_combo.set_tooltip_text("Assign selected object(s) to a Building Unit")
        self.unit_assign_combo.connect("changed", self._on_unit_assign_changed)
        self.unit_assign_bar.append(self.unit_assign_combo)
        self.unit_assign_bar.set_visible(False)
        props_inner.append(self.unit_assign_bar)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.stack.set_vhomogeneous(False)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)
        props_inner.append(self.stack)

        props_scroll = Gtk.ScrolledWindow()
        props_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        props_scroll.set_vexpand(True)
        props_scroll.set_hexpand(True)
        props_scroll.set_child(props_inner)
        self.props_scroll = props_scroll
        properties_box.append(props_scroll)

        self.content_paned.set_end_child(properties_box)
        self.content_paned.set_resize_end_child(True)
        self.content_paned.set_shrink_end_child(False)

        raw_split = int(getattr(self.config, 'LAYERS_PROPERTIES_SPLIT', 200)) if self.config else 200
        initial_split = max(120, min(raw_split, 450))
        self.content_paned.set_position(initial_split)
        self.content_paned.connect('map', self._on_paned_mapped)

        # Track per-type pill buttons (keyed in canonical order)
        self.tabs = {}
        self._tab_labels = {}

        # ─── Empty state: Plugin Project Overview Cards + BasicSummaryPanel ───
        empty_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        empty_page.set_margin_top(4)
        empty_page.set_margin_bottom(6)

        self.overview_cards_box = ProjectOverviewCardsBox(canvas, cards=overview_cards)
        empty_page.append(self.overview_cards_box)

        empty_hint = Gtk.Label(label="Select an object to inspect properties")
        empty_hint.set_xalign(0.0)
        empty_hint.set_margin_start(6)
        empty_hint.add_css_class("dim-label")
        empty_page.append(empty_hint)

        self.summary_panel = BasicSummaryPanel(canvas, compact=True)
        self.summary_panel.set_vexpand(True)
        empty_page.append(self.summary_panel)

        if hasattr(canvas, "connect"):
            canvas.connect("content-changed", lambda _c: self._on_canvas_content_updated())
            canvas.connect("config-changed", lambda _c: self._refresh_unit_labels())

        self.stack.add_titled(empty_page, "empty", "Project Summary")

        # ─── Pre-create all property pages and mixed-selection pill buttons ───
        self.wall_page = WallPropertiesWidget()
        self.wall_page.canvas = canvas
        self.stack.add_titled(self.wall_page, "wall", "Wall Properties")
        self._register_tab_pill("wall", icon_dir, "wall_properties", "Wall")

        self.room_page = RoomPropertiesWidget()
        self.room_page.canvas = canvas
        self.stack.add_titled(self.room_page, "room", "Room Properties")
        self._register_tab_pill("room", icon_dir, "draw_rooms", "Room")

        self.floor_opening_page = FloorOpeningPropertiesWidget()
        self.floor_opening_page.canvas = canvas
        self.stack.add_titled(self.floor_opening_page, "floor_opening", "Floor Opening Properties")
        self._register_tab_pill(
            "floor_opening", icon_dir, "add_floor_opening", "Opening", tooltip="Floor Opening"
        )

        self.fixture_page = FixturePropertiesWidget()
        self.fixture_page.canvas = canvas
        self.stack.add_titled(self.fixture_page, "fixture", "Fixture & Cabinet Properties")
        self._register_tab_pill(
            "fixture", icon_dir, "add_fixture", "Fixture", tooltip="Fixtures & Cabinets"
        )

        self.column_page = ColumnPropertiesWidget()
        self.column_page.canvas = canvas
        self.stack.add_titled(self.column_page, "column", "Column / Post Properties")
        self._register_tab_pill(
            "column", icon_dir, "add_column", "Column", tooltip="Columns / Posts"
        )

        self.beam_page = BeamPropertiesWidget()
        self.beam_page.canvas = canvas
        self.stack.add_titled(self.beam_page, "beam", "Beam Properties")
        self._register_tab_pill("beam", icon_dir, "add_beam", "Beam", tooltip="Beams")

        self.railing_page = RailingPropertiesWidget()
        self.railing_page.canvas = canvas
        self.stack.add_titled(self.railing_page, "railing", "Railing Properties")
        self._register_tab_pill(
            "railing", icon_dir, "add_railing", "Railing", tooltip="Railings / Guardrails"
        )

        self.text_page = TextPropertiesWidget()
        self.text_page.canvas = canvas
        self.stack.add_titled(self.text_page, "text", "Text Properties")
        self._register_tab_pill("text", icon_dir, "add_text", "Text")

        self.dimension_page = DimensionPropertiesWidget()
        self.dimension_page.canvas = canvas
        self.stack.add_titled(self.dimension_page, "dimension", "Dimension Properties")
        self._register_tab_pill("dimension", icon_dir, "add_dimension", "Dim")

        self.dimension_chain_page = DimensionChainPropertiesWidget()
        self.dimension_chain_page.canvas = canvas
        self.stack.add_titled(
            self.dimension_chain_page, "dimension_chain", "Dimension Chain Properties"
        )
        self._register_tab_pill(
            "dimension_chain", icon_dir, "add_dimension_chain", "Chain", tooltip="Dimension Chain"
        )

        self.leader_page = LeaderCalloutPropertiesWidget()
        self.leader_page.canvas = canvas
        self.stack.add_titled(self.leader_page, "leader", "Leader Callout Properties")
        self._register_tab_pill(
            "leader", icon_dir, "add_leader", "Leader", tooltip="Leader Callout"
        )

        self.window_page = WindowPropertiesWidget()
        self.window_page.canvas = canvas
        self.stack.add_titled(self.window_page, "window", "Window Properties")
        self._register_tab_pill("window", icon_dir, "add_windows", "Window")

        self.door_page = DoorPropertiesWidget()
        self.door_page.canvas = canvas
        self.stack.add_titled(self.door_page, "door", "Door Properties")
        self._register_tab_pill("door", icon_dir, "add_doors", "Door")

        self.circle_page = CirclePropertiesWidget()
        self.circle_page.canvas = canvas
        self.stack.add_titled(self.circle_page, "circle", "Circle Properties")
        self._register_tab_pill("circle", icon_dir, "add_circle", "Circle")

        self.arc_page = ArcPropertiesWidget()
        self.arc_page.canvas = canvas
        self.stack.add_titled(self.arc_page, "arc", "Arc Properties")
        self._register_tab_pill("arc", icon_dir, "add_arc", "Arc")

        self.polyline_page = PolylinePropertiesWidget()
        self.polyline_page.canvas = canvas
        self.stack.add_titled(self.polyline_page, "polyline", "Polyline Properties")
        self._register_tab_pill("polyline", icon_dir, "add_polyline", "Polyline")

        self.roof_page = RoofPropertiesWidget()
        self.roof_page.canvas = canvas
        self.stack.add_titled(self.roof_page, "roof", "Roof Properties")
        self._register_tab_pill("roof", icon_dir, "roof", "Roof")

        self.stair_page = StairPropertiesWidget()
        self.stair_page.canvas = canvas
        self.stack.add_titled(self.stair_page, "stair", "Stair Properties")
        self._register_tab_pill("stair", icon_dir, "stairs", "Stair")

        # Group inspector stack page (shown when selected items belong to a group;
        # kept out of self.tabs so the pill switcher lists individual object types).
        self.group_page = GroupPropertiesWidget()
        self.group_page.canvas = canvas
        self.stack.add_titled(self.group_page, "group", "Group Properties")

        self._sync_unit_assign_bar([])
        self.stack.set_visible_child_name("empty")

    def _register_tab_pill(
        self,
        name: str,
        icon_dir: str,
        icon_name: str,
        short_label: str,
        *,
        tooltip: str | None = None,
    ) -> Gtk.ToggleButton:
        btn = self._make_tab_button(
            name, icon_dir, icon_name, short_label=short_label, tooltip=tooltip
        )
        self.tab_bar.append(btn)
        self.tabs[name] = btn
        return btn

    def _make_tab_button(
        self,
        name: str,
        icon_dir: str,
        icon_name: str,
        *,
        short_label: str = "",
        tooltip: str | None = None,
    ) -> Gtk.ToggleButton:
        btn = Gtk.ToggleButton()
        btn.add_css_class("props-type-pill")

        pill_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        image = create_ui_icon(icon_name, pixel_size=16)
        pill_box.append(image)

        lbl = Gtk.Label(label=short_label or name.replace("_", " ").title())
        pill_box.append(lbl)
        btn.set_child(pill_box)

        btn.set_tooltip_text(tooltip or name.replace("_", " ").title())
        btn.set_sensitive(False)
        btn.set_visible(False)
        handler_id = btn.connect('toggled', lambda b: self._on_tab_toggled(b, name))
        btn.handler_id = handler_id
        self._tab_labels[name] = lbl
        return btn

    def set_overview_cards(self, cards) -> None:
        """Replace plugin Project Overview Cards shown in the empty state."""
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.set_cards(cards)

    def refresh_overview_cards(self) -> None:
        """Refresh plugin Project Overview Cards from current project state."""
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.refresh()

    def _on_canvas_content_updated(self) -> None:
        """Refresh empty-state summary, overview cards, and Building Units visibility."""
        if hasattr(self, "summary_panel"):
            self.summary_panel.refresh()
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.refresh()
        self._sync_unit_assign_bar()

    def _on_identity_mutated(self) -> None:
        """Keep LayersPanel and selection header synced after inline Name/Notes/Layer edits."""
        if hasattr(self, "layers_page") and hasattr(self.layers_page, "refresh_layer_contents"):
            self.layers_page.refresh_layer_contents()
        selected = getattr(self.canvas, "selected_items", None) or []
        self._update_selection_header_only(selected)

    def _on_quick_action_executed(self) -> None:
        """Refresh dock widgets after a Quick Action executes."""
        selected = getattr(self.canvas, "selected_items", None) or []
        self.refresh_tabs(selected)

    def _format_type_header(self, type_name: str, count: int) -> str:
        singular, plural = self._TYPE_LABELS.get(
            type_name,
            (type_name.replace("_", " ").title(), type_name.replace("_", " ").title() + "s"),
        )
        if count == 1:
            return singular
        return f"{count} {plural}"

    def _update_selection_header_only(self, selected_items) -> None:
        """Update the selection header label (e.g. after renaming a selected group)."""
        get_group_fn = getattr(self.canvas, "get_group_for_selection_item", None)
        if callable(get_group_fn) and selected_items:
            groups = []
            seen_gids = set()
            has_ungrouped = False
            for item in selected_items:
                grp = get_group_fn(item)
                if grp is not None:
                    if grp.identifier not in seen_gids:
                        seen_gids.add(grp.identifier)
                        groups.append(grp)
                else:
                    has_ungrouped = True
            if groups and not has_ungrouped:
                if len(groups) == 1:
                    g_name = str(
                        getattr(groups[0], "custom_name", "")
                        or getattr(groups[0], "name", "")
                        or ""
                    ).strip()
                    self.selection_header_label.set_text(
                        f"Group: {g_name}" if g_name else "Group"
                    )
                else:
                    self.selection_header_label.set_text(f"{len(groups)} Groups")

    def refresh_tabs(self, selected_items):
        """Update properties panel based on selection. Does NOT auto-open/close sidebar."""
        self._sync_unit_assign_bar(selected_items)
        # Detect what types are selected
        wall_items = []
        text_items = []
        dimension_items = []
        dimension_chain_items = []
        leader_items = []
        window_items = []
        door_items = []
        circle_items = []
        arc_items = []
        polyline_items = []
        roof_items = []
        roof_line_items = []
        stair_items = []
        room_items = []
        opening_items = []
        fixture_items = []
        column_items = []
        beam_items = []
        railing_items = []

        selected_groups = []
        seen_group_ids = set()
        get_group_fn = getattr(self.canvas, "get_group_for_selection_item", None)

        for item in selected_items:
            if callable(get_group_fn):
                grp = get_group_fn(item)
                if grp is not None:
                    if grp.identifier not in seen_group_ids:
                        seen_group_ids.add(grp.identifier)
                        selected_groups.append(grp)
                    # Grouped pieces must not be edited individually in PropertiesDock.
                    continue

            item_type = item["type"]
            if item_type == "wall":
                wall_items.append(item)
            elif item_type == "text":
                text_items.append(item)
            elif item_type == "dimension":
                dimension_items.append(item)
            elif item_type == "dimension_chain":
                dimension_chain_items.append(item)
            elif item_type == "leader_callout":
                leader_items.append(item)
            elif item_type == "door":
                door_items.append(item)
            elif item_type == "window":
                window_items.append(item)
            elif item_type == "circle":
                circle_items.append(item)
            elif item_type == "arc":
                arc_items.append(item)
            elif item_type == "polyline":
                polyline_items.append(item)
            elif item_type == "roof":
                roof_items.append(item)
            elif item_type in ("roof_edge", "roof_vertex"):
                r_obj = item.get("roof")
                if r_obj is not None and r_obj not in [r["object"] for r in roof_items]:
                    roof_items.append({"type": "roof", "object": r_obj})
            elif item_type == "roof_line":
                roof_line_items.append(item)
                if item.get("roof") and item["roof"] not in [r["object"] for r in roof_items]:
                    roof_items.append({"type": "roof", "object": item["roof"]})
            elif item_type == "stair":
                stair_items.append(item)
            elif item_type == "room":
                room_items.append(item)
            elif item_type == "floor_opening":
                opening_items.append(item)
            elif item_type == "fixture":
                fixture_items.append(item)
            elif item_type == "column":
                column_items.append(item)
            elif item_type == "beam":
                beam_items.append(item)
            elif item_type == "railing":
                railing_items.append(item)
            elif item_type == "opening_vertex":
                obj = item["object"]
                if isinstance(obj, tuple) and len(obj) == 2:
                    op, _idx = obj
                    if hasattr(op, 'points'):
                        opening_items.append({"type": "floor_opening", "object": op})
            elif item_type == "vertex":
                obj = item["object"]
                if isinstance(obj, tuple) and len(obj) == 2:
                    room, _idx = obj
                    if hasattr(room, 'points'):
                        room_items.append({"type": "room", "object": room})

        def _dedupe(items):
            seen = set()
            unique = []
            for it in items:
                raw = it["object"]
                if id(raw) not in seen:
                    seen.add(id(raw))
                    unique.append(raw)
            return unique

        unique_rooms = _dedupe(room_items)
        unique_openings = _dedupe(opening_items)
        unique_fixtures = _dedupe(fixture_items)
        unique_columns = _dedupe(column_items)
        unique_beams = _dedupe(beam_items)
        unique_railings = _dedupe(railing_items)

        type_counts: dict[str, int] = {
            "wall": len(wall_items),
            "room": len(unique_rooms),
            "floor_opening": len(unique_openings),
            "fixture": len(unique_fixtures),
            "column": len(unique_columns),
            "beam": len(unique_beams),
            "railing": len(unique_railings),
            "text": len(text_items),
            "dimension": len(dimension_items),
            "dimension_chain": len(dimension_chain_items),
            "leader": len(leader_items),
            "window": len(window_items),
            "door": len(door_items),
            "circle": len(circle_items),
            "arc": len(arc_items),
            "polyline": len(polyline_items),
            "roof": len(roof_items) or len(roof_line_items),
            "stair": len(stair_items),
        }

        active_types = [t for t, cnt in type_counts.items() if cnt > 0]
        is_mixed_selection = len(active_types) > 1

        # Update per-type pill buttons: only active types are sensitive and visible;
        # the horizontal pill strip itself is visible ONLY on mixed-type selections.
        for tname, btn in self.tabs.items():
            cnt = type_counts[tname]
            wants = cnt > 0
            btn.set_sensitive(wants)
            btn.set_visible(wants)
            lbl = self._tab_labels.get(tname)
            if lbl is not None:
                singular, plural = self._TYPE_LABELS.get(
                    tname, (tname.title(), tname.title() + "s")
                )
                lbl.set_text(f"{plural} ({cnt})" if cnt > 1 else singular)
        self.tab_scroll.set_visible(is_mixed_selection)

        # Update content for each type
        if type_counts["wall"]:
            self.wall_page.set_wall([item["object"] for item in wall_items])
        if type_counts["text"]:
            self.text_page.set_text([item["object"] for item in text_items])
        if type_counts["dimension"]:
            self.dimension_page.set_dimension(dimension_items[0]["object"])
        if type_counts["dimension_chain"]:
            self.dimension_chain_page.set_chain(dimension_chain_items[0]["object"])
        if type_counts["leader"]:
            self.leader_page.set_leader(leader_items[0]["object"])
        if type_counts["window"]:
            self.window_page.set_window(window_items[0]["object"])
        if type_counts["door"]:
            self.door_page.set_door(door_items[0]["object"])
        if type_counts["circle"]:
            self.circle_page.set_circle([item["object"] for item in circle_items])
        if type_counts["arc"]:
            self.arc_page.set_arc([item["object"] for item in arc_items])
        if type_counts["polyline"]:
            self.polyline_page.set_polyline([item["object"] for item in polyline_items])
        if type_counts["roof"]:
            selected_roofs = [item["object"] for item in roof_items]
            selected_roof_lines = [item["object"] for item in roof_line_items]
            selected_edge = next(
                (it["object"] for it in selected_items if it.get("type") == "roof_edge"),
                None,
            )
            self.roof_page.set_roof(
                selected_roofs,
                roof_lines=selected_roof_lines,
                selected_edge=selected_edge,
            )
        if type_counts["stair"]:
            self.stair_page.set_stairs([item["object"] for item in stair_items])
        if type_counts["room"]:
            self.room_page.set_room(unique_rooms)
        if type_counts["floor_opening"]:
            self.floor_opening_page.set_opening(unique_openings)
        if type_counts["fixture"]:
            self.fixture_page.set_fixtures(unique_fixtures)
        if type_counts["column"]:
            self.column_page.set_columns(unique_columns)
        if type_counts["beam"]:
            self.beam_page.set_beams(unique_beams)
        if type_counts["railing"]:
            self.railing_page.set_railings(unique_railings)

        has_selection = bool(active_types)
        from_layers_panel = getattr(self.canvas, '_selection_from_layers_panel', False)

        # Update inline Identity block, Quick Actions row, and clean selection header
        if has_selection:
            identity_targets = self._selected_unit_taggable_objects(selected_items)
            self.identity_bar.set_targets(identity_targets)
            self.constraints_section.set_targets(selected_items)
            self.quick_actions_bar.refresh(selected_items)
            if len(active_types) == 1:
                only_type = active_types[0]
                self.selection_header_label.set_text(
                    self._format_type_header(only_type, type_counts[only_type])
                )
            else:
                total_objs = sum(type_counts.values())
                self.selection_header_label.set_text(f"{total_objs} Objects")
        elif selected_groups:
            self.identity_bar.set_targets(selected_groups)
            self.constraints_section.set_targets(())
            self.quick_actions_bar.refresh(selected_items)
            if len(selected_groups) == 1:
                g_name = str(
                    getattr(selected_groups[0], "custom_name", "")
                    or getattr(selected_groups[0], "name", "")
                    or ""
                ).strip()
                self.selection_header_label.set_text(
                    f"Group: {g_name}" if g_name else "Group"
                )
            else:
                self.selection_header_label.set_text(f"{len(selected_groups)} Groups")
        else:
            self.identity_bar.set_targets(())
            self.constraints_section.set_targets(())
            self.quick_actions_bar.refresh(())
            self.selection_header_label.set_text("Project Overview")

        if has_selection:
            if from_layers_panel:
                return
            current_tab = self.stack.get_visible_child_name()
            keep_current = bool(current_tab and type_counts.get(current_tab, 0) > 0)

            if not keep_current:
                priority_order = (
                    "wall",
                    "text",
                    "dimension_chain",
                    "leader",
                    "dimension",
                    "window",
                    "door",
                    "circle",
                    "arc",
                    "polyline",
                    "roof",
                    "stair",
                    "fixture",
                    "column",
                    "beam",
                    "railing",
                    "floor_opening",
                    "room",
                )
                for candidate in priority_order:
                    if type_counts.get(candidate, 0) > 0:
                        self._set_active_tab(candidate)
                        self.stack.set_visible_child_name(candidate)
                        break
                self._reset_properties_scroll()
            elif not self.tabs[current_tab].get_active():
                self._set_active_tab(current_tab)
        else:
            prev_tab = self.stack.get_visible_child_name()
            for btn in self.tabs.values():
                btn.handler_block(btn.handler_id)
                btn.set_active(False)
                btn.handler_unblock(btn.handler_id)
            if selected_groups:
                self.group_page.set_groups(selected_groups, self.canvas)
                self.stack.set_visible_child_name("group")
                if prev_tab != "group":
                    self._reset_properties_scroll()
            else:
                if hasattr(self, "overview_cards_box"):
                    self.overview_cards_box.refresh()
                if hasattr(self, "summary_panel"):
                    self.summary_panel.refresh()
                self.stack.set_visible_child_name("empty")
                if prev_tab != "empty":
                    self._reset_properties_scroll()

    def _selected_unit_taggable_objects(
        self, selected_items=None
    ) -> list[object]:
        """Extract unique selected objects that can carry a ``unit_id`` tag."""
        items = (
            selected_items
            if selected_items is not None
            else getattr(self.canvas, "selected_items", []) or []
        )
        extract = getattr(self.canvas, "extract_selection_object", None)
        objs: list[object] = []
        seen: set[int] = set()
        for item in items:
            obj = None
            if callable(extract):
                ext = extract(item)
                if ext is not None:
                    obj = ext[1]
            elif isinstance(item, dict):
                raw = item.get("object")
                if isinstance(raw, tuple) and len(raw) >= 2 and item.get("type") in (
                    "door", "window"
                ):
                    obj = raw[1]
                else:
                    obj = raw
            if obj is None or id(obj) in seen:
                continue
            seen.add(id(obj))
            objs.append(obj)
        return objs

    def _sync_unit_assign_bar(self, selected_items=None) -> None:
        """Synchronize Building Units header button and assignment dropdown.

        Both the header ``Building Units...`` button and the inline ``Building unit:``
        selector stay hidden unless multi-family units are active in the project,
        avoiding confusion with imperial/metric measurement units while keeping
        ``Tools -> Building Units (Multi-Family)...`` always accessible.
        """
        units = list(getattr(self.canvas, "building_units", []) or [])
        has_units = bool(units)
        if hasattr(self, "manage_units_btn"):
            self.manage_units_btn.set_visible(has_units)

        objs = self._selected_unit_taggable_objects(selected_items)
        if not has_units or not objs:
            self.unit_assign_bar.set_visible(False)
            return
        self.unit_assign_bar.set_visible(True)

        known_ids = {u.id for u in units}
        tag_vals = {
            uid if uid in known_ids else ""
            for uid in (unit_id_of(o) for o in objs)
        }
        self._block_unit_updates = True
        try:
            self.unit_assign_combo.remove_all()
            self.unit_assign_combo.append("", "Shared / Common")
            for unit in units:
                self.unit_assign_combo.append(unit.id, unit.name)
            if len(tag_vals) == 1:
                self.unit_assign_combo.set_active_id(next(iter(tag_vals)))
            else:
                self.unit_assign_combo.append("__mixed__", "— Mixed —")
                self.unit_assign_combo.set_active_id("__mixed__")
        finally:
            self._block_unit_updates = False

    def _on_unit_assign_changed(self, combo: Gtk.ComboBoxText) -> None:
        if getattr(self, "_block_unit_updates", False):
            return
        target_id = combo.get_active_id()
        if target_id is None or target_id == "__mixed__":
            return
        objs = self._selected_unit_taggable_objects()
        is_locked = getattr(self.canvas, "is_object_on_locked_layer", None)
        unlocked = [
            o for o in objs
            if all((
                not getattr(o, "locked", False),
                not (callable(is_locked) and is_locked(o)),
            ))
        ]
        if not unlocked:
            self._sync_unit_assign_bar()
            return
        units = list(getattr(self.canvas, "building_units", []) or [])
        if hasattr(self.canvas, "save_state") and not getattr(self.canvas, "undo_stack", None):
            self.canvas.save_state()
        assign_unit(unlocked, target_id, units)
        if hasattr(self.canvas, "save_state"):
            self.canvas.save_state()
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        if hasattr(self.canvas, "emit"):
            self.canvas.emit("content-changed")
        if hasattr(self, "layers_page") and hasattr(self.layers_page, "refresh_layer_contents"):
            self.layers_page.refresh_layer_contents()

    def _on_manage_units_clicked(self, _btn: Gtk.Button) -> None:
        root = self.get_root() if hasattr(self, "get_root") else None
        parent = root if isinstance(root, Gtk.Window) else None
        show_building_units_dialog(parent, self.canvas)

    def _refresh_unit_labels(self) -> None:
        """Refresh summary, overview cards, and active property page readouts."""
        if hasattr(self, "overview_cards_box"):
            self.overview_cards_box.refresh()
        if hasattr(self, "summary_panel"):
            self.summary_panel.refresh()
        if hasattr(self, "room_page") and hasattr(self.room_page, "refresh_unit_labels"):
            self.room_page.refresh_unit_labels()
        if hasattr(self, "floor_opening_page"):
            if hasattr(self.floor_opening_page, "refresh_unit_labels"):
                self.floor_opening_page.refresh_unit_labels()
            else:
                openings = getattr(self.floor_opening_page, "current_openings", None) or []
                if openings:
                    total_sqin = sum(polygon_area(getattr(op, "points", [])) for op in openings)
                    self.floor_opening_page.area_label.set_label(
                        f"Area: {format_area_sqft(total_sqin / 144.0)}"
                    )
                else:
                    self.floor_opening_page.area_label.set_label(f"Area: {format_area_sqft(0.0)}")
        if hasattr(self, "wall_page") and hasattr(self.wall_page, "refresh_unit_labels"):
            self.wall_page.refresh_unit_labels()
        if hasattr(self, "window_page") and hasattr(self.window_page, "refresh_unit_labels"):
            self.window_page.refresh_unit_labels()
        if hasattr(self, "door_page"):
            if hasattr(self.door_page, "refresh_unit_labels"):
                self.door_page.refresh_unit_labels()
            elif hasattr(self.door_page, "_update_pocket_width_label"):
                self.door_page._update_pocket_width_label()
        if hasattr(self, "roof_page") and hasattr(self.roof_page, "refresh_unit_labels"):
            self.roof_page.refresh_unit_labels()
        if hasattr(self, "beam_page"):
            if hasattr(self.beam_page, "refresh_unit_labels"):
                self.beam_page.refresh_unit_labels()
            elif hasattr(self.beam_page, "_refresh_readouts"):
                self.beam_page._refresh_readouts()
        if hasattr(self, "railing_page"):
            if hasattr(self.railing_page, "refresh_unit_labels"):
                self.railing_page.refresh_unit_labels()
            elif hasattr(self.railing_page, "_refresh_readouts"):
                self.railing_page._refresh_readouts()
        if hasattr(self, "column_page"):
            if hasattr(self.column_page, "refresh_unit_labels"):
                self.column_page.refresh_unit_labels()
            elif hasattr(self.column_page, "_refresh_constraint_ui"):
                self.column_page._refresh_constraint_ui()
        if hasattr(self, "fixture_page") and hasattr(self.fixture_page, "refresh_unit_labels"):
            self.fixture_page.refresh_unit_labels()
        if hasattr(self, "group_page") and hasattr(self.group_page, "refresh_unit_labels"):
            self.group_page.refresh_unit_labels()
        if hasattr(self, "dimension_page") and hasattr(self.dimension_page, "refresh_unit_labels"):
            self.dimension_page.refresh_unit_labels()
        if hasattr(self, "dimension_chain_page") and hasattr(
            self.dimension_chain_page, "refresh_unit_labels"
        ):
            self.dimension_chain_page.refresh_unit_labels()
        if hasattr(self, "circle_page") and hasattr(self.circle_page, "refresh_unit_labels"):
            self.circle_page.refresh_unit_labels()
        if hasattr(self, "arc_page") and hasattr(self.arc_page, "refresh_unit_labels"):
            self.arc_page.refresh_unit_labels()
        if hasattr(self, "polyline_page") and hasattr(self.polyline_page, "refresh_unit_labels"):
            self.polyline_page.refresh_unit_labels()
        if hasattr(self, "stair_page"):
            if hasattr(self.stair_page, "refresh_unit_labels"):
                self.stair_page.refresh_unit_labels()
            else:
                stairs = getattr(self.stair_page, "current_stairs", None) or []
                if stairs and hasattr(self.stair_page, "_update_compliance_display"):
                    self.stair_page._update_compliance_display(stairs[0])

    def _reset_properties_scroll(self) -> None:
        """Reset vertical scroll position to top when switching property pages."""
        scroll = getattr(self, "props_scroll", None)
        if scroll is None:
            return
        vadj = scroll.get_vadjustment()
        if vadj is not None:
            vadj.set_value(0.0)

    def _set_active_tab(self, active_name):
        """Set the active tab while blocking signal handlers to prevent recursion."""
        for name, tab_btn in self.tabs.items():
            tab_btn.handler_block(tab_btn.handler_id)
            tab_btn.set_active(name == active_name)
            tab_btn.handler_unblock(tab_btn.handler_id)

    def _on_tab_toggled(self, button, name):
        if button.get_active():
            self.stack.set_visible_child_name(name)
            self._reset_properties_scroll()
            for n, b in self.tabs.items():
                if n != name:
                    b.handler_block(b.handler_id)
                    b.set_active(False)
                    b.handler_unblock(b.handler_id)
        else:
            button.handler_block(button.handler_id)
            button.set_active(True)
            button.handler_unblock(button.handler_id)

    def _on_toggle_sidebar(self, button):
        """Toggle the visibility of the sidebar content."""
        is_visible = self.content_paned.get_visible()
        self.content_paned.set_visible(not is_visible)

        if not is_visible:
            self.toggle_button.set_child(self.toggle_open_image)
        else:
            self.toggle_button.set_child(self.toggle_close_image)

        self.emit('sidebar-toggled', not is_visible)

    def _on_paned_mapped(self, paned):
        """Re-clamp paned position once actual widget height is known."""
        def _clamp():
            paned_h = self.content_paned.get_height()
            if paned_h > 0:
                max_pos = max(120, paned_h - 220)
                pos = self.content_paned.get_position()
                if pos > max_pos:
                    self.content_paned.set_position(max_pos)
                elif pos < 120:
                    self.content_paned.set_position(120)
            return False

        GLib.idle_add(_clamp)

