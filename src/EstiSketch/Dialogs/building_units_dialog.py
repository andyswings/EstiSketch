"""Non-modal Building Units (Light Multi-Family 1-4 Units) manager dialog."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from .window_utils import present_child_window  # noqa: E402
from ..measurement_utils import format_length_compact  # noqa: E402
from ..models.building_units import (  # noqa: E402
    MAX_BUILDING_UNITS,
    BuildingUnit,
    add_building_unit,
    assign_unit,
    compute_multi_unit_takeoff,
    duplicate_unit_mirrored,
    iter_unit_taggable_objects,
    remove_building_unit,
    suggest_mirror_coord,
    sync_linked_unit,
    sync_linked_units,
    unit_id_of,
)


from .unit_widgets import LengthSpinAdapter  # noqa: E402


def _selected_unlocked_objects(canvas: object) -> list[object]:
    """Return unique unlocked model objects currently selected on ``canvas``."""
    selected_items = getattr(canvas, "selected_items", None) or []
    extract = getattr(canvas, "extract_selection_object", None)
    is_locked = getattr(canvas, "is_object_on_locked_layer", None)

    objects: list[object] = []
    seen_ids: set[int] = set()
    for item in selected_items:
        obj = None
        if callable(extract):
            ext = extract(item)
            if ext is not None:
                obj = ext[1]
        elif isinstance(item, dict):
            raw = item.get("object")
            if isinstance(raw, tuple) and len(raw) >= 2 and item.get("type") in ("door", "window"):
                obj = raw[1]
            else:
                obj = raw
        if obj is None or id(obj) in seen_ids:
            continue
        if callable(is_locked) and is_locked(obj):
            continue
        if getattr(obj, "locked", False):
            continue
        seen_ids.add(id(obj))
        objects.append(obj)
    return objects


def _ensure_undo_baseline(canvas: object) -> None:
    """Push an initial undo snapshot if the canvas stack is currently empty."""
    if hasattr(canvas, "save_state") and not getattr(canvas, "undo_stack", None):
        canvas.save_state()


def _commit_canvas_change(canvas: object) -> None:
    """Record post-mutation undo state, redraw canvas, and emit ``content-changed``."""
    if hasattr(canvas, "save_state"):
        canvas.save_state()
    if hasattr(canvas, "queue_draw"):
        canvas.queue_draw()
    if hasattr(canvas, "emit"):
        canvas.emit("content-changed")


def _select_unit_objects(canvas: object, unit_id: str) -> None:
    """Select visible objects belonging to ``unit_id`` on ``canvas``."""
    is_visible = getattr(canvas, "is_object_on_visible_layer", None)
    selected: list[dict[str, object]] = []

    def _vis(obj: object) -> bool:
        if not getattr(obj, "visible", True):
            return False
        if callable(is_visible):
            return bool(is_visible(obj))
        return True

    for wall_set in getattr(canvas, "wall_sets", []) or []:
        for wall in wall_set:
            if unit_id_of(wall) == unit_id and _vis(wall):
                selected.append({"type": "wall", "object": wall})
    for room in getattr(canvas, "rooms", []) or []:
        if unit_id_of(room) == unit_id and _vis(room):
            selected.append({"type": "room", "object": room})
    for entry in getattr(canvas, "doors", []) or []:
        obj = entry[1] if isinstance(entry, tuple) and len(entry) >= 2 else entry
        if unit_id_of(obj) == unit_id and _vis(obj):
            selected.append({"type": "door", "object": entry})
    for entry in getattr(canvas, "windows", []) or []:
        obj = entry[1] if isinstance(entry, tuple) and len(entry) >= 2 else entry
        if unit_id_of(obj) == unit_id and _vis(obj):
            selected.append({"type": "window", "object": entry})
    for type_name, attr in (
        ("fixture", "fixtures"),
        ("stair", "stairs"),
        ("column", "columns"),
        ("beam", "beams"),
        ("floor_opening", "floor_openings"),
        ("roof", "roofs"),
    ):
        for obj in getattr(canvas, attr, []) or []:
            if unit_id_of(obj) == unit_id and _vis(obj):
                selected.append({"type": type_name, "object": obj})

    canvas.selected_items = selected  # type: ignore[attr-defined]
    if hasattr(canvas, "emit"):
        canvas.emit("selection-changed", selected)
    if hasattr(canvas, "queue_draw"):
        canvas.queue_draw()


class BuildingUnitsPanel(Gtk.Box):
    """Interactive panel for managing 1-4 building units, mirroring, and takeoffs."""

    def __init__(self, canvas: object) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.canvas = canvas
        self._block_signals = False
        for setter in (
            self.set_margin_start,
            self.set_margin_end,
            self.set_margin_top,
            self.set_margin_bottom,
        ):
            setter(12)

        # Header + 2D/3D overlay switch
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title_lbl = Gtk.Label()
        title_lbl.set_markup("<span size='large'><b>Building Units (1–4 Units)</b></span>")
        title_lbl.set_xalign(0.0)
        title_lbl.set_hexpand(True)
        header.append(title_lbl)

        overlay_lbl = Gtk.Label(label="Show Unit Color Overlay (2D & 3D)")
        overlay_lbl.add_css_class("dim-label")
        header.append(overlay_lbl)

        self._overlay_switch = Gtk.Switch()
        self._overlay_switch.set_valign(Gtk.Align.CENTER)
        self._overlay_switch.connect("state-set", self._on_overlay_toggled)
        header.append(self._overlay_switch)
        self.append(header)

        # Action toolbar
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._add_btn = Gtk.Button(label="+ Add Unit")
        self._add_btn.add_css_class("suggested-action")
        self._add_btn.connect("clicked", self._on_add_unit_clicked)
        toolbar.append(self._add_btn)

        assign_shared_btn = Gtk.Button(label="Assign Selected to Shared")
        assign_shared_btn.set_tooltip_text("Clear unit tag on selected unlocked objects")
        assign_shared_btn.connect("clicked", lambda _b: self._assign_selected(""))
        toolbar.append(assign_shared_btn)

        self._sync_all_btn = Gtk.Button(label="Sync Linked Units")
        self._sync_all_btn.set_tooltip_text("Re-mirror all linked units from their sources")
        self._sync_all_btn.connect("clicked", self._on_sync_all_clicked)
        toolbar.append(self._sync_all_btn)
        self.append(toolbar)

        # Units list
        units_scroll = Gtk.ScrolledWindow()
        units_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        units_scroll.set_min_content_height(180)
        units_scroll.set_vexpand(True)

        self._units_list = Gtk.ListBox()
        self._units_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._units_list.add_css_class("boxed-list")
        units_scroll.set_child(self._units_list)
        self.append(units_scroll)

        # Multi-Unit Takeoff breakdown
        takeoff_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        takeoff_lbl = Gtk.Label()
        takeoff_lbl.set_markup("<b>Combined Multi-Unit Takeoff</b>")
        takeoff_lbl.set_xalign(0.0)
        takeoff_lbl.set_hexpand(True)
        takeoff_hdr.append(takeoff_lbl)

        copy_btn = Gtk.Button(label="Copy Takeoff")
        copy_btn.connect("clicked", self._on_copy_takeoff_clicked)
        takeoff_hdr.append(copy_btn)
        self.append(takeoff_hdr)

        takeoff_frame = Gtk.Frame()
        takeoff_scroll = Gtk.ScrolledWindow()
        takeoff_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        takeoff_scroll.set_min_content_height(140)
        self._takeoff_view = Gtk.TextView()
        self._takeoff_view.set_editable(False)
        self._takeoff_view.set_cursor_visible(False)
        self._takeoff_view.set_monospace(True)
        self._takeoff_view.set_left_margin(8)
        self._takeoff_view.set_right_margin(8)
        self._takeoff_view.set_top_margin(6)
        self._takeoff_view.set_bottom_margin(6)
        takeoff_scroll.set_child(self._takeoff_view)
        takeoff_frame.set_child(takeoff_scroll)
        self.append(takeoff_frame)

        self.refresh()

    def _on_overlay_toggled(self, _switch: Gtk.Switch, state: bool) -> bool:
        if self._block_signals:
            return False
        self.canvas.show_unit_overlay = bool(state)  # type: ignore[attr-defined]
        if hasattr(self.canvas, "queue_draw"):
            self.canvas.queue_draw()
        if hasattr(self.canvas, "emit"):
            self.canvas.emit("content-changed")
        return False

    def _on_add_unit_clicked(self, _btn: Gtk.Button) -> None:
        units: list[BuildingUnit] = getattr(self.canvas, "building_units", [])
        if len(units) >= MAX_BUILDING_UNITS:
            return
        _ensure_undo_baseline(self.canvas)
        add_building_unit(units)
        _commit_canvas_change(self.canvas)

    def _assign_selected(self, unit_id: str) -> None:
        objs = _selected_unlocked_objects(self.canvas)
        if not objs:
            return
        units: list[BuildingUnit] = getattr(self.canvas, "building_units", [])
        _ensure_undo_baseline(self.canvas)
        assign_unit(objs, unit_id, units)
        _commit_canvas_change(self.canvas)

    def _on_sync_all_clicked(self, _btn: Gtk.Button) -> None:
        _ensure_undo_baseline(self.canvas)
        sync_linked_units(self.canvas)
        _commit_canvas_change(self.canvas)

    def _on_copy_takeoff_clicked(self, _btn: Gtk.Button) -> None:
        report = compute_multi_unit_takeoff(self.canvas).format_text_report()
        display = Gdk.Display.get_default()
        if display is None:
            return
        display.get_clipboard().set(report)

    def _open_mirror_popover(self, anchor: Gtk.Widget, unit: BuildingUnit) -> None:
        units: list[BuildingUnit] = getattr(self.canvas, "building_units", [])
        if len(units) >= MAX_BUILDING_UNITS:
            return

        popover = Gtk.Popover()
        popover.set_parent(anchor)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for setter in (
            vbox.set_margin_start,
            vbox.set_margin_end,
            vbox.set_margin_top,
            vbox.set_margin_bottom,
        ):
            setter(10)
        vbox.set_size_request(260, -1)
        popover.set_child(vbox)

        hdr = Gtk.Label(label=f"Mirror '{unit.name}'", xalign=0.0)
        hdr.add_css_class("heading")
        vbox.append(hdr)

        axis_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        axis_row.append(Gtk.Label(label="Axis:", xalign=0.0))
        axis_dd = Gtk.DropDown.new_from_strings(["X (Left/Right)", "Y (Top/Bottom)"])
        axis_dd.set_hexpand(True)
        axis_row.append(axis_dd)
        vbox.append(axis_row)

        coord_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        coord_lbl = Gtk.Label(label="Mirror Coord (in):", xalign=0.0)
        coord_row.append(coord_lbl)
        init_coord = suggest_mirror_coord(self.canvas, unit.id, axis="x")
        coord_adj = Gtk.Adjustment(
            value=init_coord,
            lower=-100000.0,
            upper=100000.0,
            step_increment=6.0,
            page_increment=24.0,
        )
        coord_spin = Gtk.SpinButton(adjustment=coord_adj, climb_rate=1.0, digits=2)
        coord_spin.set_hexpand(True)
        coord_row.append(coord_spin)
        coord_adapter = LengthSpinAdapter(
            coord_spin,
            -100000.0,
            100000.0,
            6.0,
            2,
            initial_in=init_coord,
            label=coord_lbl,
            label_template="Mirror Coord ({unit}):",
        )
        vbox.append(coord_row)

        def _on_axis_changed(_dd: Gtk.DropDown, _pspec: object) -> None:
            ax = "x" if axis_dd.get_selected() == 0 else "y"
            coord_adapter.set_inches(suggest_mirror_coord(self.canvas, unit.id, axis=ax))

        axis_dd.connect("notify::selected", _on_axis_changed)

        link_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        link_lbl = Gtk.Label(label="Keep Linked", xalign=0.0)
        link_lbl.set_hexpand(True)
        link_row.append(link_lbl)
        link_switch = Gtk.Switch()
        link_switch.set_active(True)
        link_row.append(link_switch)
        vbox.append(link_row)

        create_btn = Gtk.Button(label="Create Mirrored Unit")
        create_btn.add_css_class("suggested-action")

        def _do_mirror(_b: Gtk.Button) -> None:
            ax = "x" if axis_dd.get_selected() == 0 else "y"
            coord = coord_adapter.read_inches()
            linked = bool(link_switch.get_active())
            _ensure_undo_baseline(self.canvas)
            duplicate_unit_mirrored(
                self.canvas,
                unit.id,
                axis=ax,
                coord=coord,
                linked=linked,
            )
            popover.popdown()
            _commit_canvas_change(self.canvas)

        create_btn.connect("clicked", _do_mirror)
        vbox.append(create_btn)
        popover.popup()

    def _build_unit_row(self, unit: BuildingUnit, unit_names: dict[str, str]) -> Gtk.ListBoxRow:
        units: list[BuildingUnit] = getattr(self.canvas, "building_units", [])
        row = Gtk.ListBoxRow()
        row.set_activatable(False)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for setter in (
            outer.set_margin_start,
            outer.set_margin_end,
            outer.set_margin_top,
            outer.set_margin_bottom,
        ):
            setter(6)

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        color_btn = Gtk.ColorButton()
        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue, rgba.alpha = (
            float(unit.color[0]),
            float(unit.color[1]),
            float(unit.color[2]),
            1.0,
        )
        color_btn.set_rgba(rgba)

        def _on_color_set(btn: Gtk.ColorButton) -> None:
            c = btn.get_rgba()
            _ensure_undo_baseline(self.canvas)
            unit.color = (float(c.red), float(c.green), float(c.blue))
            _commit_canvas_change(self.canvas)

        color_btn.connect("color-set", _on_color_set)
        top.append(color_btn)

        name_entry = Gtk.Entry()
        name_entry.set_text(unit.name)
        name_entry.set_hexpand(True)

        def _commit_name(*_args: object) -> None:
            new_name = name_entry.get_text().strip()
            if not new_name or new_name == unit.name:
                return
            _ensure_undo_baseline(self.canvas)
            unit.name = new_name
            _commit_canvas_change(self.canvas)

        name_entry.connect("activate", _commit_name)
        top.append(name_entry)

        rename_btn = Gtk.Button(label="Rename")
        rename_btn.connect("clicked", _commit_name)
        top.append(rename_btn)

        remove_btn = Gtk.Button(label="Remove")
        remove_btn.add_css_class("destructive-action")

        def _on_remove(_b: Gtk.Button) -> None:
            _ensure_undo_baseline(self.canvas)
            remove_building_unit(units, unit.id, iter_unit_taggable_objects(self.canvas))
            _commit_canvas_change(self.canvas)

        remove_btn.connect("clicked", _on_remove)
        top.append(remove_btn)
        outer.append(top)

        if unit.linked and unit.linked_source_id:
            src_name = unit_names.get(unit.linked_source_id, unit.linked_source_id)
            ax_lbl = unit.mirror_axis.upper() or "X"
            coord_txt = format_length_compact(unit.mirror_coord)
            link_lbl = Gtk.Label(
                label=f"Linked: Mirrors {src_name} @ {ax_lbl}={coord_txt}",
                xalign=0.0,
            )
            link_lbl.add_css_class("dim-label")
            outer.append(link_lbl)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)

        assign_btn = Gtk.Button(label="Assign Selected")
        assign_btn.connect("clicked", lambda _b, uid=unit.id: self._assign_selected(uid))
        actions.append(assign_btn)

        select_btn = Gtk.Button(label="Select Unit")
        select_btn.connect("clicked", lambda _b, uid=unit.id: _select_unit_objects(self.canvas, uid))
        actions.append(select_btn)

        mirror_btn = Gtk.Button(label="Mirror...")
        mirror_btn.set_sensitive(len(units) < MAX_BUILDING_UNITS)
        mirror_btn.connect(
            "clicked", lambda b, u=unit: self._open_mirror_popover(b, u)
        )
        actions.append(mirror_btn)

        if unit.linked and unit.linked_source_id:
            sync_btn = Gtk.Button(label="Sync")

            def _on_sync(_b: Gtk.Button, uid: str = unit.id) -> None:
                _ensure_undo_baseline(self.canvas)
                sync_linked_unit(self.canvas, uid)
                _commit_canvas_change(self.canvas)

            sync_btn.connect("clicked", _on_sync)
            actions.append(sync_btn)

        outer.append(actions)
        row.set_child(outer)
        return row

    def refresh(self) -> None:
        """Synchronize widgets with ``self.canvas.building_units`` and takeoff totals."""
        units: list[BuildingUnit] = list(getattr(self.canvas, "building_units", []) or [])
        self._block_signals = True
        try:
            self._overlay_switch.set_active(
                bool(getattr(self.canvas, "show_unit_overlay", False))
            )
        finally:
            self._block_signals = False

        self._add_btn.set_sensitive(len(units) < MAX_BUILDING_UNITS)
        self._sync_all_btn.set_sensitive(any(u.linked for u in units))

        while True:
            child = self._units_list.get_first_child()
            if child is None:
                break
            self._units_list.remove(child)

        if not units:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_activatable(False)
            lbl = Gtk.Label(
                label="No building units yet. Click '+ Add Unit' for duplex/triplex/quadplex mode.",
                xalign=0.0,
            )
            lbl.set_wrap(True)
            for setter in (
                lbl.set_margin_start,
                lbl.set_margin_end,
                lbl.set_margin_top,
                lbl.set_margin_bottom,
            ):
                setter(8)
            lbl.add_css_class("dim-label")
            empty_row.set_child(lbl)
            self._units_list.append(empty_row)
        else:
            unit_names = {u.id: u.name for u in units}
            for unit in units:
                self._units_list.append(self._build_unit_row(unit, unit_names))

        report = compute_multi_unit_takeoff(self.canvas).format_text_report()
        self._takeoff_view.get_buffer().set_text(report)


def show_building_units_dialog(
    parent: Gtk.Window | None,
    canvas: object,
) -> Gtk.Window:
    """Open a non-modal Building Units manager window synced with ``canvas``."""
    win = Gtk.Window(
        title="Building Units (Multi-Family)",
        transient_for=parent,
        modal=False,
    )
    win.set_default_size(580, 560)
    win.set_resizable(True)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    win.set_child(root)

    panel = BuildingUnitsPanel(canvas)
    panel.set_hexpand(True)
    panel.set_vexpand(True)
    root.append(panel)

    root.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    footer.set_margin_start(14)
    footer.set_margin_end(14)
    footer.set_margin_top(8)
    footer.set_margin_bottom(8)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    close_btn = Gtk.Button(label="Close")
    close_btn.add_css_class("suggested-action")
    close_btn.connect("clicked", lambda _b: win.close())
    footer.append(close_btn)
    root.append(footer)

    handler_id: int | None = None
    if hasattr(canvas, "connect"):
        handler_id = canvas.connect("content-changed", lambda _c: panel.refresh())

    def _on_close(_w: Gtk.Window) -> bool:
        if handler_id is not None and hasattr(canvas, "disconnect"):
            try:
                canvas.disconnect(handler_id)
            except (TypeError, ValueError):
                pass
        return False

    win.connect("close-request", _on_close)

    key_ctrl = Gtk.EventControllerKey.new()
    key_ctrl.connect(
        "key-pressed",
        lambda _c, kv, _kc, _st: (win.close(), True)[1] if kv == Gdk.KEY_Escape else False,
    )
    win.add_controller(key_ctrl)

    present_child_window(win, parent)
    return win
