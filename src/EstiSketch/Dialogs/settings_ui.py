"""Categorized GTK4 application and project Settings dialog."""

from __future__ import annotations

from types import SimpleNamespace
from collections.abc import Mapping
from typing import Callable, Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .. import config as app_config  # noqa: E402
from ._tab_memory import bind_stack_tab_memory  # noqa: E402
from ..measurement_utils import (  # noqa: E402
    UNITS_FEET_INCHES,
    UNIT_SYSTEMS,
    inches_to_unit,
    set_unit_system,
    unit_to_inches,
)
from ..settings_schema import (  # noqa: E402
    SETTINGS_PAGES,
    SettingField,
    SettingGroup,
    coerce_setting_value,
    format_field_choices,
    format_field_label,
    format_field_tooltip,
    iter_setting_fields,
    length_spin_spec,
)

_SettingGetter = Callable[[], object]
_SettingSetter = Callable[[object], None]


def _build_field_control(
    dialog: Gtk.Dialog,
    field: SettingField,
    current_value: object,
    unit_system: str = UNITS_FEET_INCHES,
    unit_refreshers: list[Callable[[str], None]] | None = None,
) -> tuple[Gtk.Widget, _SettingGetter, _SettingSetter, Gtk.Widget]:
    """Create the GTK4 input widget, getter/setter, and sensitivity target for ``field``."""
    if field.kind in ("int", "float"):
        if field.is_length:
            min_in = 0.0 if field.min_value is None else float(field.min_value)
            canonical_inches = [float(coerce_setting_value(field, current_value, min_in))]
            dirty = [False]
            updating = [False]
            current_unit = [unit_system]

            lo, hi, step, digits = length_spin_spec(field, unit_system)
            adj = Gtk.Adjustment(
                value=inches_to_unit(canonical_inches[0], unit_system),
                lower=lo,
                upper=hi,
                step_increment=step,
                page_increment=step * 5.0,
                page_size=0.0,
            )
            spin = Gtk.SpinButton(
                adjustment=adj,
                climb_rate=step,
                digits=digits,
            )
            spin.set_numeric(True)
            spin.set_width_chars(8)
            spin.set_halign(Gtk.Align.END)

            def _on_spin_value_changed(_spin: Gtk.SpinButton) -> None:
                if not updating[0]:
                    dirty[0] = True

            spin.connect("value-changed", _on_spin_value_changed)

            def _refresh_length_spin(new_unit: str) -> None:
                if dirty[0]:
                    canonical_inches[0] = unit_to_inches(spin.get_value(), current_unit[0])
                new_lo, new_hi, new_step, new_digits = length_spin_spec(field, new_unit)
                display_val = inches_to_unit(canonical_inches[0], new_unit)
                updating[0] = True
                try:
                    spin.set_digits(new_digits)
                    spin.set_climb_rate(new_step)
                    adj.configure(display_val, new_lo, new_hi, new_step, new_step * 5.0, 0.0)
                    current_unit[0] = new_unit
                finally:
                    updating[0] = False

            if unit_refreshers is not None:
                unit_refreshers.append(_refresh_length_spin)

            def _get_len() -> int | float:
                inches_val = (
                    unit_to_inches(spin.get_value(), current_unit[0])
                    if dirty[0]
                    else canonical_inches[0]
                )
                return int(round(inches_val)) if field.kind == "int" else float(inches_val)

            def _set_len(val: object) -> None:
                canonical_inches[0] = float(coerce_setting_value(field, val, min_in))
                dirty[0] = False
                _refresh_length_spin(current_unit[0])

            return spin, _get_len, _set_len, spin

        min_v = 0.0 if field.min_value is None else float(field.min_value)
        max_v = 10000.0 if field.max_value is None else float(field.max_value)
        step = float(field.step or 1.0)
        adj = Gtk.Adjustment(
            value=float(coerce_setting_value(field, current_value, min_v)),
            lower=min_v,
            upper=max_v,
            step_increment=step,
            page_increment=step * 5.0,
            page_size=0.0,
        )
        spin = Gtk.SpinButton(
            adjustment=adj,
            climb_rate=step,
            digits=0 if field.kind == "int" else int(field.digits),
        )
        spin.set_numeric(True)
        spin.set_width_chars(8)
        spin.set_halign(Gtk.Align.END)

        def _get() -> int | float:
            return int(round(spin.get_value())) if field.kind == "int" else float(spin.get_value())

        def _set(val: object) -> None:
            coerced = coerce_setting_value(field, val, min_v)
            spin.set_value(float(coerced))

        return spin, _get, _set, spin

    if field.kind == "bool":
        switch = Gtk.Switch()
        switch.set_active(bool(current_value))
        switch.set_halign(Gtk.Align.END)
        switch.set_valign(Gtk.Align.CENTER)
        return switch, switch.get_active, lambda val: switch.set_active(bool(val)), switch

    if field.kind == "choice":
        combo = Gtk.ComboBoxText()
        choices = format_field_choices(field, unit_system)
        for choice_id, choice_label in choices:
            combo.append(choice_id, choice_label)
        fallback = choices[0][0] if choices else ""
        coerced = str(coerce_setting_value(field, current_value, fallback))
        combo.set_active_id(coerced)
        combo.set_halign(Gtk.Align.END)

        if field.key == "WALL_NEAR_FOOT_BEHAVIOR" and unit_refreshers is not None:
            def _refresh_choice(new_unit: str) -> None:
                active_id = combo.get_active_id()
                combo.remove_all()
                new_choices = format_field_choices(field, new_unit)
                for cid, clabel in new_choices:
                    combo.append(cid, clabel)
                combo.set_active_id(active_id if active_id is not None else fallback)

            unit_refreshers.append(_refresh_choice)

        def _get() -> str:
            active_id = combo.get_active_id()
            if active_id is not None:
                return str(active_id)
            return fallback

        def _set(val: object) -> None:
            combo.set_active_id(str(coerce_setting_value(field, val, fallback)))

        return combo, _get, _set, combo

    if field.kind == "file_path":
        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        entry = Gtk.Entry()
        entry.set_text(str(current_value or ""))
        entry.set_width_chars(22)
        entry.set_hexpand(True)
        if field.placeholder:
            entry.set_placeholder_text(field.placeholder)

        browse_btn = Gtk.Button(label="Browse...")

        def _on_pick_done(
            file_dlg: Gtk.FileDialog,
            result: Gio.AsyncResult,
            _user_data: object,
        ) -> None:
            try:
                picked = file_dlg.open_finish(result)
            except Exception:
                return
            if picked is not None:
                path = picked.get_path()
                if path:
                    entry.set_text(path)

        def _on_browse_clicked(_btn: Gtk.Button) -> None:
            file_dlg = Gtk.FileDialog.new()
            file_dlg.set_title(f"Select {field.label}")
            file_dlg.set_modal(True)
            file_dlg.open(dialog, None, _on_pick_done, None)

        browse_btn.connect("clicked", _on_browse_clicked)
        box.append(entry)
        box.append(browse_btn)

        return (
            box,
            lambda: entry.get_text().strip(),
            lambda val: entry.set_text(str(val or "")),
            box,
        )

    entry = Gtk.Entry()
    entry.set_text(str(current_value or ""))
    entry.set_width_chars(22)
    if field.placeholder:
        entry.set_placeholder_text(field.placeholder)
    if field.is_secret:
        entry.set_visibility(False)
        entry.set_invisible_char("•")
    return (
        entry,
        lambda: entry.get_text().strip(),
        lambda val: entry.set_text(str(val or "")),
        entry,
    )


def _create_group_widget(
    dialog: Gtk.Dialog,
    group: SettingGroup,
    config_constants: SimpleNamespace,
    getters: dict[str, _SettingGetter],
    setters: dict[str, _SettingSetter],
    widgets_by_key: dict[str, Gtk.Widget],
    labels_by_key: dict[str, Gtk.Label],
    defaults: Mapping[str, object] | None = None,
    unit_system: str = UNITS_FEET_INCHES,
    unit_refreshers: list[Callable[[str], None]] | None = None,
) -> Gtk.Box:
    """Build a titled settings section card/grid for one ``SettingGroup``."""
    section_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    heading = Gtk.Label()
    heading.set_markup(f"<b>{GLib.markup_escape_text(group.title)}</b>")
    heading.set_xalign(0.0)
    section_box.append(heading)

    if group.description:
        desc = Gtk.Label(label=group.description)
        desc.set_xalign(0.0)
        desc.set_wrap(True)
        desc.add_css_class("dim-label")
        section_box.append(desc)

    grid = Gtk.Grid(column_spacing=16, row_spacing=10)
    grid.set_margin_top(4)
    grid.set_margin_bottom(4)
    section_box.append(grid)

    resolved_defaults = defaults if defaults is not None else app_config.DEFAULT_SETTINGS
    for row_idx, field in enumerate(group.fields):
        lbl = Gtk.Label(label=format_field_label(field, unit_system))
        lbl.set_xalign(0.0)
        lbl.set_hexpand(True)
        lbl.set_wrap(True)
        tooltip = format_field_tooltip(field, unit_system)
        if tooltip:
            lbl.set_tooltip_text(tooltip)
        grid.attach(lbl, 0, row_idx, 1, 1)

        current = getattr(config_constants, field.key, resolved_defaults.get(field.key))
        widget, getter, setter, sensitive_target = _build_field_control(
            dialog,
            field,
            current,
            unit_system=unit_system,
            unit_refreshers=unit_refreshers,
        )
        if tooltip:
            widget.set_tooltip_text(tooltip)
        grid.attach(widget, 1, row_idx, 1, 1)

        if unit_refreshers is not None and (
            field.is_length or field.key == "WALL_NEAR_FOOT_BEHAVIOR"
        ):
            def _make_label_refresher(
                target_field: SettingField,
                target_lbl: Gtk.Label,
                target_widget: Gtk.Widget,
            ) -> Callable[[str], None]:
                def _refresh_label(new_unit: str) -> None:
                    target_lbl.set_label(format_field_label(target_field, new_unit))
                    new_tip = format_field_tooltip(target_field, new_unit)
                    target_lbl.set_tooltip_text(new_tip or None)
                    target_widget.set_tooltip_text(new_tip or None)

                return _refresh_label

            unit_refreshers.append(_make_label_refresher(field, lbl, widget))

        getters[field.key] = getter
        setters[field.key] = setter
        widgets_by_key[field.key] = sensitive_target
        labels_by_key[field.key] = lbl

    if group.action_label and callable(group.action_callback):
        action_cb = group.action_callback
        action_btn = Gtk.Button(label=group.action_label)
        action_btn.set_halign(Gtk.Align.START)
        action_btn.set_margin_top(4)
        action_btn.connect("clicked", lambda _btn, cb=action_cb: cb())
        section_box.append(action_btn)

    return section_box


def create_settings_dialog(
    parent: Gtk.Window | None,
    config_constants: SimpleNamespace,
    canvas: object,
    extra_groups: Sequence[tuple[str, SettingGroup]] = (),
    extra_defaults: dict[str, object] | None = None,
    initial_page_id: str | None = None,
) -> Gtk.Dialog:
    """Create the categorized GTK4 Settings dialog with ``Gtk.StackSidebar``."""
    title = getattr(config_constants, "SETTINGS_TITLE", "Settings")
    ok_label = getattr(config_constants, "OK_LABEL", "OK")
    cancel_label = getattr(config_constants, "CANCEL_LABEL", "Cancel")

    dialog = Gtk.Dialog(
        title=title,
        transient_for=parent,
        modal=True,
    )
    dialog.set_default_size(780, 560)
    dialog.set_resizable(True)
    dialog.add_buttons(
        cancel_label,
        Gtk.ResponseType.CANCEL,
        ok_label,
        Gtk.ResponseType.OK,
    )
    ok_widget = dialog.get_widget_for_response(Gtk.ResponseType.OK)
    if ok_widget is not None:
        ok_widget.add_css_class("suggested-action")

    content_area = dialog.get_content_area()
    content_area.set_spacing(0)

    root_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    root_box.set_hexpand(True)
    root_box.set_vexpand(True)
    content_area.append(root_box)

    stack = Gtk.Stack()
    stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
    stack.set_hexpand(True)
    stack.set_vexpand(True)

    sidebar = Gtk.StackSidebar()
    sidebar.set_stack(stack)
    sidebar.set_size_request(195, -1)
    sidebar.set_vexpand(True)

    sidebar_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    sidebar_col.append(sidebar)

    restore_btn = Gtk.Button(label="Restore Defaults")
    restore_btn.set_margin_start(10)
    restore_btn.set_margin_end(10)
    restore_btn.set_margin_bottom(10)
    restore_btn.set_tooltip_text(
        "Reset preferences in this dialog to default values (click OK to save)."
    )
    sidebar_col.append(restore_btn)

    root_box.append(sidebar_col)
    root_box.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
    root_box.append(stack)

    getters: dict[str, _SettingGetter] = {}
    setters: dict[str, _SettingSetter] = {}
    widgets_by_key: dict[str, Gtk.Widget] = {}
    labels_by_key: dict[str, Gtk.Label] = {}
    page_containers: dict[str, Gtk.Box] = {}

    defaults = dict(app_config.DEFAULT_SETTINGS)
    if extra_defaults:
        defaults.update(extra_defaults)

    raw_units = str(getattr(config_constants, "UNITS", defaults.get("UNITS", UNITS_FEET_INCHES)))
    initial_units = raw_units if raw_units in UNIT_SYSTEMS else UNITS_FEET_INCHES
    unit_refreshers: list[Callable[[str], None]] = []

    all_fields: list[SettingField] = list(iter_setting_fields())

    def _add_page(page_id: str, title: str) -> Gtk.Box:
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)

        page_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        page_box.set_margin_start(20)
        page_box.set_margin_end(20)
        page_box.set_margin_top(16)
        page_box.set_margin_bottom(16)
        scrolled.set_child(page_box)

        page_containers[page_id] = page_box
        stack.add_titled(scrolled, page_id, title)
        return page_box

    for page in SETTINGS_PAGES:
        page_box = _add_page(page.page_id, page.title)
        for idx, group in enumerate(page.groups):
            if idx > 0:
                page_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
            page_box.append(
                _create_group_widget(
                    dialog,
                    group,
                    config_constants,
                    getters,
                    setters,
                    widgets_by_key,
                    labels_by_key,
                    defaults=defaults,
                    unit_system=initial_units,
                    unit_refreshers=unit_refreshers,
                )
            )

    for target_page_id, group in extra_groups:
        target_box = page_containers.get(target_page_id)
        if target_box is None:
            if target_page_id == "plugins":
                page_title = "Plugins"
            elif target_page_id == "ai_local_models":
                page_title = "AI / Local Models"
            else:
                page_title = target_page_id.replace("_", " ").title()
            target_box = _add_page(target_page_id, page_title)
        else:
            target_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        target_box.append(
            _create_group_widget(
                dialog,
                group,
                config_constants,
                getters,
                setters,
                widgets_by_key,
                labels_by_key,
                defaults=defaults,
                unit_system=initial_units,
                unit_refreshers=unit_refreshers,
            )
        )
        all_fields.extend(group.fields)

    from ..ui.workspace_prefs import PINNABLE_SHORTCUT_COMMANDS, merge_pinned_commands

    pinned_checks: dict[str, Gtk.CheckButton] = {}
    workspace_box = page_containers.get("workspace_ui")
    if workspace_box is not None:
        workspace_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        pin_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        pin_title = Gtk.Label(label="Pinned Quick-Access Shortcuts (Ctrl+K)")
        pin_title.set_xalign(0.0)
        pin_title.add_css_class("heading")
        pin_section.append(pin_title)
        pin_desc = Gtk.Label(
            label=(
                "Checked actions stay pinned at the top of the Ctrl+K Command Palette. "
                "Custom commands pinned with Ctrl+D are preserved."
            )
        )
        pin_desc.set_xalign(0.0)
        pin_desc.set_wrap(True)
        pin_desc.add_css_class("dim-label")
        pin_section.append(pin_desc)

        pin_grid = Gtk.Grid(column_spacing=16, row_spacing=4)
        cur_pinned = {
            str(cid) for cid in (getattr(config_constants, "FAVORITE_COMMANDS", None) or [])
        }
        for idx, (cmd_id, cmd_label) in enumerate(PINNABLE_SHORTCUT_COMMANDS):
            chk = Gtk.CheckButton(label=cmd_label)
            chk.set_active(cmd_id in cur_pinned)
            pinned_checks[cmd_id] = chk
            pin_grid.attach(chk, idx % 2, idx // 2, 1, 1)
        pin_section.append(pin_grid)

        clear_pins_btn = Gtk.Button(label="Clear Pinned Shortcuts")
        clear_pins_btn.add_css_class("flat")
        clear_pins_btn.set_halign(Gtk.Align.START)
        clear_pins_btn.connect(
            "clicked",
            lambda _b: [c.set_active(False) for c in pinned_checks.values()],
        )
        pin_section.append(clear_pins_btn)
        workspace_box.append(pin_section)

    # Display active autosave & rolling backup folder paths on the Files & Recovery page.
    files_box = page_containers.get("files")
    if files_box is not None:
        files_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        paths_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        paths_title = Gtk.Label()
        paths_title.set_markup("<b>Storage Locations</b>")
        paths_title.set_xalign(0.0)
        paths_box.append(paths_title)

        autosave_lbl = Gtk.Label(
            label=f"Auto-save folder: {app_config.get_autosave_dir()}"
        )
        autosave_lbl.set_xalign(0.0)
        autosave_lbl.set_selectable(True)
        autosave_lbl.set_wrap(True)
        autosave_lbl.add_css_class("dim-label")
        paths_box.append(autosave_lbl)

        backups_lbl = Gtk.Label(
            label=f"Backups folder: {app_config.get_backups_dir()}"
        )
        backups_lbl.set_xalign(0.0)
        backups_lbl.set_selectable(True)
        backups_lbl.set_wrap(True)
        backups_lbl.add_css_class("dim-label")
        paths_box.append(backups_lbl)
        files_box.append(paths_box)

    # Project-level setting stored on the canvas / project XML rather than settings.json.
    cut_ceiling_switch = Gtk.Switch()
    cut_ceiling_switch.set_active(
        bool(getattr(canvas, "cut_lower_ceiling_under_stairs", False))
    )
    cut_ceiling_switch.set_halign(Gtk.Align.END)
    cut_ceiling_switch.set_valign(Gtk.Align.CENTER)

    defaults_box = page_containers.get("defaults")
    if defaults_box is not None:
        defaults_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        proj_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        proj_heading = Gtk.Label()
        proj_heading.set_markup("<b>Current Project Settings</b>")
        proj_heading.set_xalign(0.0)
        proj_section.append(proj_heading)

        proj_grid = Gtk.Grid(column_spacing=16, row_spacing=10)
        proj_lbl = Gtk.Label(label="Cut lower-level ceiling under stairs")
        proj_lbl.set_xalign(0.0)
        proj_lbl.set_hexpand(True)
        proj_lbl.set_tooltip_text(
            "Also deduct the stair opening from the ceiling area of rooms on "
            "the level below. Saved with the project."
        )
        proj_grid.attach(proj_lbl, 0, 0, 1, 1)
        proj_grid.attach(cut_ceiling_switch, 1, 0, 1, 1)
        proj_section.append(proj_grid)
        defaults_box.append(proj_section)

    # Wire dependent controls (e.g., AUTO_SAVE_INTERVAL depends on ENABLE_AUTO_SAVE).
    dependent_fields = [
        field for field in all_fields if field.depends_on is not None
    ]

    def _sync_dependencies() -> None:
        for field in dependent_fields:
            parent_key = field.depends_on
            if parent_key is None or parent_key not in getters:
                continue
            enabled = bool(getters[parent_key]())
            if field.key in widgets_by_key:
                widgets_by_key[field.key].set_sensitive(enabled)
            if field.key in labels_by_key:
                labels_by_key[field.key].set_sensitive(enabled)

    for field in dependent_fields:
        parent_widget = widgets_by_key.get(field.depends_on or "")
        if isinstance(parent_widget, Gtk.Switch):
            parent_widget.connect("notify::active", lambda *_args: _sync_dependencies())

    _sync_dependencies()

    def _refresh_units(new_unit: str) -> None:
        if new_unit not in UNIT_SYSTEMS:
            return
        for refresher in unit_refreshers:
            refresher(new_unit)

    units_widget = widgets_by_key.get("UNITS")
    if isinstance(units_widget, Gtk.ComboBoxText):
        def _on_units_changed(combo: Gtk.ComboBoxText) -> None:
            selected = combo.get_active_id()
            if selected is not None and selected in UNIT_SYSTEMS:
                _refresh_units(str(selected))

        units_widget.connect("changed", _on_units_changed)

    def _on_restore_defaults(_btn: Gtk.Button) -> None:
        default_units = str(defaults.get("UNITS", UNITS_FEET_INCHES))
        if default_units not in UNIT_SYSTEMS:
            default_units = UNITS_FEET_INCHES
        units_setter = setters.get("UNITS")
        if units_setter is not None:
            units_setter(default_units)
        _refresh_units(default_units)
        for field in all_fields:
            if field.key == "UNITS":
                continue
            setter = setters.get(field.key)
            if setter is not None:
                setter(defaults.get(field.key))
        default_pins = {str(cid) for cid in (defaults.get("FAVORITE_COMMANDS") or [])}
        for cmd_id, chk in pinned_checks.items():
            chk.set_active(cmd_id in default_pins)
        _sync_dependencies()

    restore_btn.connect("clicked", _on_restore_defaults)

    def _apply_changes() -> None:
        for field in all_fields:
            getter = getters.get(field.key)
            if getter is None:
                continue
            raw_val = getter()
            coerced = coerce_setting_value(field, raw_val, defaults.get(field.key))
            setattr(config_constants, field.key, coerced)

        if pinned_checks:
            existing_pins = [
                str(cid) for cid in (getattr(config_constants, "FAVORITE_COMMANDS", None) or [])
            ]
            checked_map = {cid: bool(chk.get_active()) for cid, chk in pinned_checks.items()}
            config_constants.FAVORITE_COMMANDS = merge_pinned_commands(
                existing_pins, checked_map
            )

        set_unit_system(str(getattr(config_constants, "UNITS", "feet_inches")))

        new_cut = cut_ceiling_switch.get_active()
        if new_cut != bool(getattr(canvas, "cut_lower_ceiling_under_stairs", False)):
            setattr(canvas, "cut_lower_ceiling_under_stairs", new_cut)
            if hasattr(canvas, "emit"):
                canvas.emit("content-changed")

        snap_manager = getattr(canvas, "snap_manager", None)
        if snap_manager is not None:
            if hasattr(snap_manager, "sync_from_config"):
                snap_manager.sync_from_config()
            else:
                snap_manager.snap_enabled = bool(
                    getattr(config_constants, "SNAP_ENABLED", True)
                )
                snap_manager.snap_threshold = float(
                    getattr(config_constants, "SNAP_THRESHOLD", 4.0)
                )

        if hasattr(canvas, "emit"):
            canvas.emit("config-changed")
        if hasattr(canvas, "queue_draw"):
            canvas.queue_draw()

    dialog.connect(
        "response",
        lambda _d, response: _apply_changes() if response == Gtk.ResponseType.OK else None,
    )

    def _refresh_from_config() -> None:
        for field in all_fields:
            setter = setters.get(field.key)
            if setter is not None:
                setter(getattr(config_constants, field.key, defaults.get(field.key)))
        cur_pins = {
            str(cid) for cid in (getattr(config_constants, "FAVORITE_COMMANDS", None) or [])
        }
        for cmd_id, chk in pinned_checks.items():
            chk.set_active(cmd_id in cur_pins)
        _sync_dependencies()

    dialog.refresh_from_config = _refresh_from_config  # type: ignore[attr-defined]

    def _select_page(page_id: str) -> bool:
        if page_id and page_id in page_containers:
            stack.set_visible_child_name(page_id)
            return True
        return False

    dialog.select_page = _select_page  # type: ignore[attr-defined]
    bind_stack_tab_memory(
        stack,
        "estisketch.settings",
        explicit_page=initial_page_id if initial_page_id in page_containers else None,
        valid_pages=set(page_containers.keys()),
    )

    return dialog
