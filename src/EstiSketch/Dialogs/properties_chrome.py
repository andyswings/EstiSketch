"""Modular GTK4 chrome widgets for the streamlined PropertiesDock.

Contains:
- ``ObjectIdentityBar``: Inline Name, Layer, and Notes/Comment editor for selected
  objects and groups.
- ``ObjectQuickActionsBar``: Compact wrapping row of contextual actions powered
  by ``EstiSketch.ui.context_actions.resolve_context_actions``.
- ``ProjectOverviewCardsBox``: Plugin-extensible Project Overview Card slot shown
  in the ``PropertiesDock`` empty state beside ``BasicSummaryPanel``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
import warnings

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk, Pango  # noqa: E402

from ..Canvas.stroke_utils import (  # noqa: E402
    LINE_STYLES,
    LINE_WEIGHTS,
    normalize_line_style,
    normalize_line_weight,
)
from ..components import ObjectGroup  # noqa: E402
from ..plugins.api import ProjectOverviewCardSpec  # noqa: E402
from ..ui.context_actions import ContextActionSpec, resolve_context_actions  # noqa: E402

_CHROME_CSS = """
.props-selection-header {
    font-weight: 700;
    font-size: 13px;
}

.props-type-pill {
    padding: 2px 8px;
    min-height: 24px;
    border-radius: 999px;
    font-size: 11px;
}

.props-identity-box {
    background-color: alpha(@theme_fg_color, 0.04);
    border: 1px solid alpha(@borders, 0.8);
    border-radius: 8px;
    padding: 6px 8px;
}

.props-quick-actions-btn {
    padding: 2px 8px;
    min-height: 24px;
    font-size: 11px;
}

.props-overview-card {
    background-color: alpha(@theme_fg_color, 0.04);
    border: 1px solid @borders;
    border-radius: 8px;
    padding: 8px 10px;
}

.props-overview-title {
    font-weight: 700;
    font-size: 12px;
}

.props-overview-badge {
    font-size: 10px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 999px;
    background-color: alpha(@theme_selected_bg_color, 0.18);
    color: @theme_fg_color;
}
"""
_INSTALLED_CSS_DISPLAYS: set[Gdk.Display] = set()
_MIXED_SENTINEL = "__mixed__"


def ensure_properties_chrome_css(display: Gdk.Display | None) -> None:
    """Install streamlined PropertiesDock CSS once per GDK display."""
    if display is None or display in _INSTALLED_CSS_DISPLAYS:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_CHROME_CSS)
    else:
        provider.load_from_data(_CHROME_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _INSTALLED_CSS_DISPLAYS.add(display)


def _format_layer_location(canvas: object, layer: object) -> str:
    """Format a compact ``Layer · Level`` label matching LayersPanel."""
    layer_name = str(getattr(layer, "name", "") or "Layer")
    level_id = str(getattr(layer, "level_id", "") or "")
    if not level_id:
        return layer_name
    for lvl in getattr(canvas, "levels", ()) or ():
        if getattr(lvl, "id", "") == level_id:
            lvl_name = str(getattr(lvl, "name", "") or "")
            if lvl_name:
                return f"{layer_name} · {lvl_name}"
    return layer_name


def _is_target_locked(canvas: object, obj: object) -> bool:
    """Return True if ``obj`` itself or its layer is locked."""
    if bool(getattr(obj, "locked", False)):
        return True
    checker = getattr(canvas, "is_object_on_locked_layer", None)
    if callable(checker) and not isinstance(obj, ObjectGroup):
        return bool(checker(obj))
    return False


class ObjectIdentityBar(Gtk.Box):
    """Compact inline editor for selected object Name, Layer, and Notes/Comment."""

    def __init__(
        self,
        canvas: object,
        *,
        on_mutated: Callable[[], None] | None = None,
    ) -> None:
        """Create an inline identity bar bound to ``canvas``."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._canvas = canvas
        self._on_mutated = on_mutated
        self._targets: list[object] = []
        self._block_updates: bool = False
        self._name_mixed: bool = False
        self._notes_mixed: bool = False
        self._initial_name: str = ""
        self._initial_notes: str = ""

        self.add_css_class("props-identity-box")
        self.set_margin_start(4)
        self.set_margin_end(4)
        self.set_margin_top(4)
        self.set_margin_bottom(4)

        grid = Gtk.Grid(column_spacing=6, row_spacing=5)
        grid.set_hexpand(True)
        self.append(grid)

        name_lbl = Gtk.Label(label="Name:")
        name_lbl.set_xalign(0.0)
        name_lbl.add_css_class("dim-label")
        grid.attach(name_lbl, 0, 0, 1, 1)

        self.name_entry = Gtk.Entry()
        self.name_entry.set_hexpand(True)
        self.name_entry.set_placeholder_text("Custom name...")
        self.name_entry.connect("activate", lambda _e: self.commit_text_edits())
        name_focus = Gtk.EventControllerFocus.new()
        name_focus.connect("leave", lambda _c: self.commit_text_edits())
        self.name_entry.add_controller(name_focus)
        grid.attach(self.name_entry, 1, 0, 1, 1)

        layer_lbl = Gtk.Label(label="Layer:")
        layer_lbl.set_xalign(0.0)
        layer_lbl.add_css_class("dim-label")
        grid.attach(layer_lbl, 0, 1, 1, 1)

        self.layer_combo = Gtk.ComboBoxText()
        self.layer_combo.set_hexpand(True)
        self.layer_combo.set_tooltip_text("Move selected object(s) to another layer")
        self.layer_combo.connect("changed", self._on_layer_changed)
        grid.attach(self.layer_combo, 1, 1, 1, 1)

        notes_lbl = Gtk.Label(label="Notes:")
        notes_lbl.set_xalign(0.0)
        notes_lbl.add_css_class("dim-label")
        grid.attach(notes_lbl, 0, 2, 1, 1)

        self.notes_entry = Gtk.Entry()
        self.notes_entry.set_hexpand(True)
        self.notes_entry.set_placeholder_text("Add note or spec comment...")
        self.notes_entry.connect("activate", lambda _e: self.commit_text_edits())
        notes_focus = Gtk.EventControllerFocus.new()
        notes_focus.connect("leave", lambda _c: self.commit_text_edits())
        self.notes_entry.add_controller(notes_focus)
        grid.attach(self.notes_entry, 1, 2, 1, 1)

        line_lbl = Gtk.Label(label="Line:")
        line_lbl.set_xalign(0.0)
        line_lbl.add_css_class("dim-label")
        grid.attach(line_lbl, 0, 3, 1, 1)

        line_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.line_style_combo = Gtk.ComboBoxText()
        self.line_style_combo.set_hexpand(True)
        self.line_style_combo.set_tooltip_text("Per-object 2D line type (or inherit from layer)")
        for sid, slabel in LINE_STYLES:
            self.line_style_combo.append(sid, slabel)
        self.line_style_combo.connect("changed", self._on_line_style_changed)
        line_box.append(self.line_style_combo)

        self.line_weight_combo = Gtk.ComboBoxText()
        self.line_weight_combo.set_hexpand(True)
        self.line_weight_combo.set_tooltip_text(
            "Per-object on-screen 2D line weight (or inherit from layer)"
        )
        for wid, wlabel in LINE_WEIGHTS:
            self.line_weight_combo.append(wid, wlabel)
        self.line_weight_combo.connect("changed", self._on_line_weight_changed)
        line_box.append(self.line_weight_combo)
        grid.attach(line_box, 1, 3, 1, 1)

        self.set_visible(False)

    def set_targets(self, targets: Sequence[object]) -> None:
        """Populate Name, Layer, and Notes fields from ``targets``."""
        self._targets = [obj for obj in targets if obj is not None]
        if not self._targets:
            self.set_visible(False)
            return

        unlocked = [obj for obj in self._targets if not _is_target_locked(self._canvas, obj)]
        editable = bool(unlocked)

        names = {str(getattr(obj, "custom_name", "") or "") for obj in self._targets}
        notes = {str(getattr(obj, "comment", "") or "") for obj in self._targets}
        layer_targets = [obj for obj in self._targets if hasattr(obj, "layer_id")]
        layer_ids = {str(getattr(obj, "layer_id", "") or "") for obj in layer_targets}
        layers = list(getattr(self._canvas, "layers", ()) or ())

        self._block_updates = True
        try:
            self._name_mixed = len(names) > 1
            if self._name_mixed:
                self._initial_name = ""
                self.name_entry.set_text("")
                self.name_entry.set_placeholder_text("— Mixed names —")
            else:
                val = next(iter(names))
                self._initial_name = val
                self.name_entry.set_text(val)
                self.name_entry.set_placeholder_text("Custom name...")
            self.name_entry.set_sensitive(editable)

            self._notes_mixed = len(notes) > 1
            if self._notes_mixed:
                self._initial_notes = ""
                self.notes_entry.set_text("")
                self.notes_entry.set_placeholder_text("— Mixed notes —")
                self.notes_entry.set_tooltip_text("Multiple objects have different notes")
            else:
                nval = next(iter(notes))
                self._initial_notes = nval
                self.notes_entry.set_text(nval)
                self.notes_entry.set_placeholder_text("Add note or spec comment...")
                self.notes_entry.set_tooltip_text(nval or "Add note or spec comment...")
            self.notes_entry.set_sensitive(editable)

            self.layer_combo.remove_all()
            known_layer_ids: set[str] = set()
            for lyr in layers:
                lid = str(getattr(lyr, "id", "") or "")
                if not lid:
                    continue
                known_layer_ids.add(lid)
                self.layer_combo.append(lid, _format_layer_location(self._canvas, lyr))

            if len(layer_ids) == 1:
                only_lid = next(iter(layer_ids))
                if only_lid in known_layer_ids:
                    self.layer_combo.set_active_id(only_lid)
                else:
                    self.layer_combo.append(_MIXED_SENTINEL, "— Unassigned —")
                    self.layer_combo.set_active_id(_MIXED_SENTINEL)
            elif len(layer_ids) > 1:
                self.layer_combo.append(_MIXED_SENTINEL, "— Mixed layers —")
                self.layer_combo.set_active_id(_MIXED_SENTINEL)

            self.layer_combo.set_sensitive(
                editable and bool(layer_targets) and bool(known_layer_ids)
            )

            non_group_targets = [obj for obj in self._targets if not isinstance(obj, ObjectGroup)]
            line_editable = editable and bool(non_group_targets)
            styles = {
                normalize_line_style(
                    getattr(obj, "line_style", "") or getattr(obj, "style", "by_layer")
                )
                for obj in non_group_targets
            }
            weights = {
                normalize_line_weight(getattr(obj, "line_weight", "by_layer"))
                for obj in non_group_targets
            }
            self.line_style_combo.remove_all()
            for sid, slabel in LINE_STYLES:
                self.line_style_combo.append(sid, slabel)
            if len(styles) == 1:
                self.line_style_combo.set_active_id(next(iter(styles)))
            elif len(styles) > 1:
                self.line_style_combo.append(_MIXED_SENTINEL, "— Mixed —")
                self.line_style_combo.set_active_id(_MIXED_SENTINEL)
            self.line_style_combo.set_sensitive(line_editable)

            self.line_weight_combo.remove_all()
            for wid, wlabel in LINE_WEIGHTS:
                self.line_weight_combo.append(wid, wlabel)
            if len(weights) == 1:
                self.line_weight_combo.set_active_id(next(iter(weights)))
            elif len(weights) > 1:
                self.line_weight_combo.append(_MIXED_SENTINEL, "— Mixed —")
                self.line_weight_combo.set_active_id(_MIXED_SENTINEL)
            self.line_weight_combo.set_sensitive(line_editable)
        finally:
            self._block_updates = False

        self.set_visible(True)

    def commit_text_edits(self) -> bool:
        """Apply edited Name and Notes values to all unlocked targets when changed."""
        if self._block_updates or not self._targets:
            return False

        unlocked = [obj for obj in self._targets if not _is_target_locked(self._canvas, obj)]
        if not unlocked:
            return False

        new_name = self.name_entry.get_text().strip()
        new_notes = self.notes_entry.get_text().strip()

        name_changed = (
            bool(new_name) if self._name_mixed else new_name != self._initial_name
        )
        notes_changed = (
            bool(new_notes) if self._notes_mixed else new_notes != self._initial_notes
        )
        if not name_changed and not notes_changed:
            return False

        if hasattr(self._canvas, "save_state") and not getattr(
            self._canvas, "undo_stack", None
        ):
            self._canvas.save_state()

        for obj in unlocked:
            if name_changed:
                setattr(obj, "custom_name", new_name)
                if isinstance(obj, ObjectGroup) and new_name:
                    setattr(obj, "name", new_name)
            if notes_changed:
                setattr(obj, "comment", new_notes)

        if name_changed:
            self._name_mixed = False
            self._initial_name = new_name
            self.name_entry.set_placeholder_text("Custom name...")
        if notes_changed:
            self._notes_mixed = False
            self._initial_notes = new_notes
            self.notes_entry.set_placeholder_text("Add note or spec comment...")
            self.notes_entry.set_tooltip_text(new_notes or "Add note or spec comment...")

        if hasattr(self._canvas, "save_state"):
            self._canvas.save_state()
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if self._on_mutated is not None:
            self._on_mutated()
        return True

    def _on_line_style_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self._targets:
            return
        raw_id = combo.get_active_id()
        if not raw_id or raw_id == _MIXED_SENTINEL:
            return
        norm = normalize_line_style(raw_id)
        unlocked = [
            obj
            for obj in self._targets
            if not isinstance(obj, ObjectGroup) and not _is_target_locked(self._canvas, obj)
        ]
        if not unlocked:
            return
        for obj in unlocked:
            setattr(obj, "line_style", norm)
            if hasattr(obj, "style"):
                setattr(obj, "style", norm)
        if hasattr(self._canvas, "save_state"):
            self._canvas.save_state()
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if self._on_mutated is not None:
            self._on_mutated()

    def _on_line_weight_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self._targets:
            return
        raw_id = combo.get_active_id()
        if not raw_id or raw_id == _MIXED_SENTINEL:
            return
        norm = normalize_line_weight(raw_id)
        unlocked = [
            obj
            for obj in self._targets
            if not isinstance(obj, ObjectGroup) and not _is_target_locked(self._canvas, obj)
        ]
        if not unlocked:
            return
        for obj in unlocked:
            setattr(obj, "line_weight", norm)
        if hasattr(self._canvas, "save_state"):
            self._canvas.save_state()
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if self._on_mutated is not None:
            self._on_mutated()
        return True

    def _on_layer_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self._targets:
            return
        target_layer_id = combo.get_active_id()
        if not target_layer_id or target_layer_id == _MIXED_SENTINEL:
            return

        unlocked = [
            obj
            for obj in self._targets
            if hasattr(obj, "layer_id") and not _is_target_locked(self._canvas, obj)
        ]
        if not unlocked:
            self.set_targets(self._targets)
            return

        if hasattr(self._canvas, "save_state") and not getattr(
            self._canvas, "undo_stack", None
        ):
            self._canvas.save_state()

        moved_any = False
        move_obj = getattr(self._canvas, "move_object_to_layer", None)
        move_grp = getattr(self._canvas, "move_group_to_layer", None)
        for obj in unlocked:
            if str(getattr(obj, "layer_id", "") or "") == target_layer_id:
                continue
            if isinstance(obj, ObjectGroup) and callable(move_grp):
                if move_grp(obj, target_layer_id, save_undo=False):
                    moved_any = True
            elif callable(move_obj):
                if move_obj(obj, target_layer_id, save_undo=False):
                    moved_any = True
            else:
                setattr(obj, "layer_id", target_layer_id)
                moved_any = True

        if not moved_any:
            return

        if hasattr(self._canvas, "save_state"):
            self._canvas.save_state()
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if self._on_mutated is not None:
            self._on_mutated()
        return True

    def _on_line_style_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self._targets:
            return
        raw_id = combo.get_active_id()
        if not raw_id or raw_id == _MIXED_SENTINEL:
            return
        norm = normalize_line_style(raw_id)
        unlocked = [
            obj
            for obj in self._targets
            if not isinstance(obj, ObjectGroup) and not _is_target_locked(self._canvas, obj)
        ]
        if not unlocked:
            return
        for obj in unlocked:
            setattr(obj, "line_style", norm)
            if hasattr(obj, "style"):
                setattr(obj, "style", norm)
        if hasattr(self._canvas, "save_state"):
            self._canvas.save_state()
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if self._on_mutated is not None:
            self._on_mutated()

    def _on_line_weight_changed(self, combo: Gtk.ComboBoxText) -> None:
        if self._block_updates or not self._targets:
            return
        raw_id = combo.get_active_id()
        if not raw_id or raw_id == _MIXED_SENTINEL:
            return
        norm = normalize_line_weight(raw_id)
        unlocked = [
            obj
            for obj in self._targets
            if not isinstance(obj, ObjectGroup) and not _is_target_locked(self._canvas, obj)
        ]
        if not unlocked:
            return
        for obj in unlocked:
            setattr(obj, "line_weight", norm)
        if hasattr(self._canvas, "save_state"):
            self._canvas.save_state()
        if hasattr(self._canvas, "queue_draw"):
            self._canvas.queue_draw()
        if hasattr(self._canvas, "emit"):
            self._canvas.emit("content-changed")
        if self._on_mutated is not None:
            self._on_mutated()


class ObjectQuickActionsBar(Gtk.Box):
    """Compact wrapping row of contextual quick actions for the active selection."""

    def __init__(
        self,
        canvas: object,
        *,
        on_activate_tool: Callable[[str], None] | None = None,
        on_after_action: Callable[[], None] | None = None,
    ) -> None:
        """Create a compact quick-actions strip backed by ``resolve_context_actions``."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._canvas = canvas
        self._on_activate_tool = on_activate_tool
        self._on_after_action = on_after_action
        self.action_buttons: dict[str, Gtk.Button] = {}

        self.set_margin_start(4)
        self.set_margin_end(4)
        self.set_margin_bottom(4)

        self._flow = Gtk.FlowBox()
        self._flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self._flow.set_homogeneous(False)
        self._flow.set_row_spacing(4)
        self._flow.set_column_spacing(4)
        self._flow.set_max_children_per_line(4)
        self.append(self._flow)

        self.set_visible(False)

    def _clear_actions(self) -> None:
        child = self._flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._flow.remove(child)
            child = nxt
        self.action_buttons.clear()

    def _on_clicked(self, _btn: Gtk.Button, callback: Callable[[], None]) -> None:
        callback()
        if self._on_after_action is not None:
            self._on_after_action()

    def refresh(self, selected_items: Sequence[object] | None = None) -> list[ContextActionSpec]:
        """Rebuild quick action buttons for the active canvas selection."""
        self._clear_actions()
        items = (
            selected_items
            if selected_items is not None
            else getattr(self._canvas, "selected_items", ()) or ()
        )
        if not items:
            self.set_visible(False)
            return []

        state = resolve_context_actions(
            self._canvas,
            on_activate_tool=self._on_activate_tool,
        )
        enabled_actions = [spec for spec in state.actions if spec.enabled]
        if not enabled_actions:
            self.set_visible(False)
            return []

        for spec in enabled_actions:
            btn = Gtk.Button(label=spec.label)
            btn.add_css_class("props-quick-actions-btn")
            if spec.style == "suggested":
                btn.add_css_class("suggested-action")
            elif spec.style == "destructive":
                btn.add_css_class("destructive-action")
            tooltip = f"{spec.tooltip} ({spec.shortcut})" if spec.shortcut else spec.tooltip
            btn.set_tooltip_text(tooltip)
            btn.connect("clicked", self._on_clicked, spec.callback)
            self._flow.append(btn)
            self.action_buttons[spec.action_id] = btn

        self.set_visible(True)
        return enabled_actions


class ProjectOverviewCardsBox(Gtk.Box):
    """Plugin-extensible Project Overview Card slot for the PropertiesDock empty state."""

    def __init__(
        self,
        canvas: object,
        cards: Sequence[ProjectOverviewCardSpec] = (),
    ) -> None:
        """Create a container rendering registered :class:`ProjectOverviewCardSpec` items."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._canvas = canvas
        self._cards: tuple[ProjectOverviewCardSpec, ...] = tuple(cards)
        self.card_widgets: dict[str, Gtk.Widget] = {}
        self.action_buttons: dict[str, Gtk.Button] = {}
        self.summary_labels: dict[str, Gtk.Label] = {}
        self.selector_dropdowns: dict[str, Gtk.DropDown] = {}
        self._refreshing: bool = False

        self.set_margin_start(4)
        self.set_margin_end(4)
        self.set_visible(False)
        self.refresh()

    def set_cards(self, cards: Sequence[ProjectOverviewCardSpec]) -> None:
        """Replace registered overview card specs (used on startup and plugin hot-reload)."""
        self._cards = tuple(
            sorted(cards, key=lambda item: (-item.priority, item.card_id))
        )
        self.refresh()

    def _clear(self) -> None:
        child = self.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.remove(child)
            child = nxt
        self.card_widgets.clear()
        self.action_buttons.clear()
        self.summary_labels.clear()
        self.selector_dropdowns.clear()

    def refresh(self) -> list[str]:
        """Re-evaluate all registered overview cards and update the empty-state slot."""
        if self._refreshing:
            return list(self.card_widgets.keys())
        self._refreshing = True
        try:
            return self._refresh_inner()
        finally:
            self._refreshing = False

    def _refresh_inner(self) -> list[str]:
        self._clear()
        rendered_ids: list[str] = []

        for spec in self._cards:
            try:
                if spec.is_visible is not None and not bool(spec.is_visible(self._canvas)):
                    continue
                summary = str(spec.get_summary(self._canvas) or "").strip()
                detail = (
                    str(spec.get_detail(self._canvas) or "").strip()
                    if spec.get_detail is not None
                    else ""
                )
                badge = (
                    str(spec.get_badge(self._canvas) or "").strip()
                    if spec.get_badge is not None
                    else ""
                )
                selector_options = (
                    list(spec.get_selector_options(self._canvas) or ())
                    if spec.get_selector_options is not None
                    and spec.on_select_option is not None
                    else []
                )
                selected_opt = (
                    spec.get_selected_option(self._canvas)
                    if selector_options and spec.get_selected_option is not None
                    else None
                )
            except Exception as exc:  # noqa: BLE001
                warnings.warn(
                    f"Overview card '{spec.card_id}' failed to render: {exc}",
                    UserWarning,
                    stacklevel=2,
                )
                continue

            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            card.add_css_class("props-overview-card")

            header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            title_lbl = Gtk.Label(label=spec.title)
            title_lbl.add_css_class("props-overview-title")
            title_lbl.set_xalign(0.0)
            title_lbl.set_hexpand(True)
            header_row.append(title_lbl)

            if badge:
                badge_lbl = Gtk.Label(label=badge)
                badge_lbl.add_css_class("props-overview-badge")
                header_row.append(badge_lbl)
            card.append(header_row)

            if selector_options and spec.on_select_option is not None:
                opt_ids = [str(oid) for oid, _lbl in selector_options]
                opt_labels = [str(lbl) for _oid, lbl in selector_options]
                sel_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                if spec.selector_label:
                    sel_lbl = Gtk.Label(label=spec.selector_label)
                    sel_lbl.set_xalign(0.0)
                    sel_row.append(sel_lbl)
                dd = Gtk.DropDown(model=Gtk.StringList.new(opt_labels))
                dd.set_hexpand(True)
                if selected_opt is not None and str(selected_opt) in opt_ids:
                    dd.set_selected(opt_ids.index(str(selected_opt)))

                def _on_sel_changed(
                    widget: Gtk.DropDown,
                    _pspec: object,
                    ids: list[str] = opt_ids,
                    cb: Callable[[str], None] = spec.on_select_option,
                ) -> None:
                    if self._refreshing:
                        return
                    idx = int(widget.get_selected())
                    if 0 <= idx < len(ids):
                        cb(ids[idx])

                dd.connect("notify::selected", _on_sel_changed)
                sel_row.append(dd)
                card.append(sel_row)
                self.selector_dropdowns[spec.card_id] = dd

            if summary:
                summary_lbl = Gtk.Label(label=summary)
                summary_lbl.set_xalign(0.0)
                summary_lbl.set_wrap(True)
                summary_lbl.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
                card.append(summary_lbl)
                self.summary_labels[spec.card_id] = summary_lbl

            if detail:
                detail_lbl = Gtk.Label(label=detail)
                detail_lbl.set_xalign(0.0)
                detail_lbl.set_wrap(True)
                detail_lbl.add_css_class("dim-label")
                card.append(detail_lbl)

            if spec.action_label and spec.on_action is not None:
                btn = Gtk.Button(label=spec.action_label)
                btn.set_halign(Gtk.Align.START)
                btn.set_margin_top(2)
                btn.connect("clicked", lambda _b, cb=spec.on_action: cb())
                card.append(btn)
                self.action_buttons[spec.card_id] = btn

            self.append(card)
            self.card_widgets[spec.card_id] = card
            rendered_ids.append(spec.card_id)

        self.set_visible(bool(rendered_ids))
        return rendered_ids


def _notify_canvas_changed(canvas: object | None) -> None:
    """Sync associative dimensions, emit ``content-changed``, and queue a redraw."""
    if canvas is None:
        return
    from ..geometry.annotations import sync_associative_dimensions

    sync_associative_dimensions(canvas)
    emit_fn = getattr(canvas, "emit", None)
    if callable(emit_fn):
        emit_fn("content-changed")
    queue_fn = getattr(canvas, "queue_draw", None)
    if callable(queue_fn):
        queue_fn()
