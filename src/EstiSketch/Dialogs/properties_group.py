"""Object group property editor widget for PropertiesDock."""

from __future__ import annotations


import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..measurement_utils import unit_suffix  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402



class GroupPropertiesWidget(Gtk.Box):
    """Inspector and whole-group transform controls for selected ObjectGroups."""

    def __init__(self) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.current_groups: list[object] = []
        self.canvas = None
        self._block_updates = False
        self.set_margin_top(6)
        self.set_margin_bottom(6)
        self.set_margin_start(6)
        self.set_margin_end(6)

        frame = Gtk.Frame(label="Group Properties")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(6)
        box.set_margin_end(6)
        frame.set_child(box)
        self.append(frame)

        self.info_label = Gtk.Label(
            label=(
                "Objects in a group cannot be edited individually. "
                "Move, rotate, or scale the group as a whole, or ungroup to edit pieces."
            ),
            xalign=0.0,
        )
        self.info_label.set_wrap(True)
        self.info_label.add_css_class("dim-label")
        box.append(self.info_label)

        self.members_label = Gtk.Label(label="", xalign=0.0)
        self.members_label.set_wrap(True)
        box.append(self.members_label)

        # Group Name
        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        name_row.append(Gtk.Label(label="Name:"))
        self.name_entry = Gtk.Entry()
        self.name_entry.set_hexpand(True)
        self.name_entry.connect("activate", self._on_name_apply)
        name_row.append(self.name_entry)
        self.name_apply_btn = Gtk.Button(label="Set")
        self.name_apply_btn.connect("clicked", self._on_name_apply)
        name_row.append(self.name_apply_btn)
        box.append(name_row)

        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Move (unit-aware)
        self._move_hdr = Gtk.Label(label=f"Move Group ({unit_suffix()})", xalign=0.0)
        self._move_hdr.add_css_class("heading")
        box.append(self._move_hdr)

        move_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        move_row.append(Gtk.Label(label="ΔX:"))
        self.dx_spin = Gtk.SpinButton.new_with_range(-10000.0, 10000.0, 1.0)
        self.dx_spin.set_digits(2)
        self.dx_spin.set_hexpand(True)
        move_row.append(self.dx_spin)
        self._dx_adapter = LengthSpinAdapter(
            self.dx_spin, -10000.0, 10000.0, 1.0, 2, initial_in=0.0
        )
        move_row.append(Gtk.Label(label="ΔY:"))
        self.dy_spin = Gtk.SpinButton.new_with_range(-10000.0, 10000.0, 1.0)
        self.dy_spin.set_digits(2)
        self.dy_spin.set_hexpand(True)
        move_row.append(self.dy_spin)
        self._dy_adapter = LengthSpinAdapter(
            self.dy_spin, -10000.0, 10000.0, 1.0, 2, initial_in=0.0
        )
        self.move_btn = Gtk.Button(label="Move")
        self.move_btn.connect("clicked", self._on_move_clicked)
        move_row.append(self.move_btn)
        box.append(move_row)

        # Rotate (degrees)
        rot_hdr = Gtk.Label(label="Rotate Group (°)", xalign=0.0)
        rot_hdr.add_css_class("heading")
        box.append(rot_hdr)

        self.rot_quick_buttons: list[Gtk.Button] = []
        rot_quick = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for lbl, deg in [("↺ 90°", -90.0), ("↻ 90°", 90.0), ("180°", 180.0)]:
            btn = Gtk.Button(label=lbl)
            btn.set_hexpand(True)
            btn.connect("clicked", lambda _b, d=deg: self._apply_rotate(d))
            rot_quick.append(btn)
            self.rot_quick_buttons.append(btn)
        box.append(rot_quick)

        rot_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        rot_row.append(Gtk.Label(label="Angle:"))
        self.angle_spin = Gtk.SpinButton.new_with_range(-360.0, 360.0, 5.0)
        self.angle_spin.set_digits(1)
        self.angle_spin.set_value(90.0)
        self.angle_spin.set_hexpand(True)
        rot_row.append(self.angle_spin)
        self.rotate_btn = Gtk.Button(label="Rotate")
        self.rotate_btn.connect("clicked", lambda _b: self._apply_rotate(self.angle_spin.get_value()))
        rot_row.append(self.rotate_btn)
        box.append(rot_row)

        # Scale (%)
        scale_hdr = Gtk.Label(label="Scale Group (%)", xalign=0.0)
        scale_hdr.add_css_class("heading")
        box.append(scale_hdr)

        self.scale_quick_buttons: list[Gtk.Button] = []
        scale_quick = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for lbl, factor in [("50%", 0.5), ("150%", 1.5), ("200%", 2.0)]:
            btn = Gtk.Button(label=lbl)
            btn.set_hexpand(True)
            btn.connect("clicked", lambda _b, f=factor: self._apply_scale(f))
            scale_quick.append(btn)
            self.scale_quick_buttons.append(btn)
        box.append(scale_quick)

        scale_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        scale_row.append(Gtk.Label(label="Scale:"))
        self.scale_spin = Gtk.SpinButton.new_with_range(10.0, 1000.0, 10.0)
        self.scale_spin.set_digits(1)
        self.scale_spin.set_value(100.0)
        self.scale_spin.set_hexpand(True)
        scale_row.append(self.scale_spin)
        self.scale_btn = Gtk.Button(label="Scale")
        self.scale_btn.connect(
            "clicked", lambda _b: self._apply_scale(self.scale_spin.get_value() / 100.0)
        )
        scale_row.append(self.scale_btn)
        box.append(scale_row)

        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        # Actions: Lock, Ungroup, Delete
        action_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.lock_btn = Gtk.ToggleButton(label="Lock")
        self.lock_btn.set_hexpand(True)
        self.lock_btn.connect("toggled", self._on_lock_toggled)
        action_row.append(self.lock_btn)

        self.ungroup_btn = Gtk.Button(label="Ungroup")
        self.ungroup_btn.set_hexpand(True)
        self.ungroup_btn.connect("clicked", self._on_ungroup_clicked)
        action_row.append(self.ungroup_btn)

        self.delete_btn = Gtk.Button(label="Delete Group")
        self.delete_btn.add_css_class("destructive-action")
        self.delete_btn.set_hexpand(True)
        self.delete_btn.connect("clicked", self._on_delete_clicked)
        action_row.append(self.delete_btn)
        box.append(action_row)

    def set_groups(self, groups: list[object], canvas=None) -> None:
        """Bind selected ``ObjectGroup`` instance(s) to the group inspector."""
        self._block_updates = True
        try:
            self.canvas = canvas
            self.current_groups = list(groups)
            if not self.current_groups:
                return
            first = self.current_groups[0]
            single = len(self.current_groups) == 1
            self.name_entry.set_sensitive(single)
            self.name_apply_btn.set_sensitive(single)
            if single:
                name = getattr(first, "custom_name", "") or getattr(first, "name", "") or "Group"
                self.name_entry.set_text(name)
                members = (
                    canvas.get_group_members(first)
                    if canvas and hasattr(canvas, "get_group_members")
                    else []
                )
                self.members_label.set_text(f"Members: {len(members)} locked together")
            else:
                self.name_entry.set_text(f"({len(self.current_groups)} groups selected)")
                total = sum(
                    len(canvas.get_group_members(g))
                    if canvas and hasattr(canvas, "get_group_members")
                    else len(getattr(g, "member_ids", []))
                    for g in self.current_groups
                )
                self.members_label.set_text(
                    f"Groups: {len(self.current_groups)} ({total} total members)"
                )

            all_locked = all(bool(getattr(g, "locked", False)) for g in self.current_groups)
            self.lock_btn.set_active(all_locked)
            self.lock_btn.set_label("Unlock" if all_locked else "Lock")

            any_locked = any(bool(getattr(g, "locked", False)) for g in self.current_groups)
            for widget in (
                self.dx_spin,
                self.dy_spin,
                self.move_btn,
                self.angle_spin,
                self.rotate_btn,
                self.scale_spin,
                self.scale_btn,
                self.delete_btn,
                *self.rot_quick_buttons,
                *self.scale_quick_buttons,
            ):
                widget.set_sensitive(not any_locked)
        finally:
            self._block_updates = False

    def _on_name_apply(self, *_args: object) -> None:
        if self._block_updates or len(self.current_groups) != 1 or not self.canvas:
            return
        new_name = self.name_entry.get_text().strip()
        if not new_name:
            return
        grp = self.current_groups[0]
        grp.custom_name = new_name
        grp.name = new_name
        if hasattr(self.canvas, "save_state"):
            self.canvas.save_state()
        if hasattr(self.canvas, "emit"):
            self.canvas.emit("content-changed")
        self.canvas.queue_draw()

    def refresh_unit_labels(self) -> None:
        """Refresh group move header and delta spin adapters for the active unit system."""
        was_blocked = self._block_updates
        self._block_updates = True
        try:
            self._dx_adapter.refresh_units()
            self._dy_adapter.refresh_units()
        finally:
            self._block_updates = was_blocked
        self._move_hdr.set_label(f"Move Group ({unit_suffix()})")

    def _on_move_clicked(self, _btn: object) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        dx = float(self._dx_adapter.read_inches())
        dy = float(self._dy_adapter.read_inches())
        if abs(dx) <= 1e-9 and abs(dy) <= 1e-9:
            return
        moved_any = False
        for grp in self.current_groups:
            if self.canvas.translate_group(grp, dx, dy, save_undo=False):
                moved_any = True
        if moved_any:
            if hasattr(self.canvas, "save_state"):
                self.canvas.save_state()
            if hasattr(self.canvas, "emit"):
                self.canvas.emit("content-changed")

    def _apply_rotate(self, angle_deg: float) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        last_idx = len(self.current_groups) - 1
        for idx, grp in enumerate(self.current_groups):
            self.canvas.rotate_group(grp, angle_deg, save_undo=(idx == last_idx))

    def _apply_scale(self, factor: float) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        last_idx = len(self.current_groups) - 1
        for idx, grp in enumerate(self.current_groups):
            self.canvas.scale_group(grp, factor, save_undo=(idx == last_idx))

    def _on_lock_toggled(self, btn: Gtk.ToggleButton) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        locked = btn.get_active()
        for grp in list(self.current_groups):
            self.canvas.set_group_locked(grp, locked)

    def _on_ungroup_clicked(self, _btn: object) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        for grp in list(self.current_groups):
            self.canvas.ungroup(grp)

    def _on_delete_clicked(self, _btn: object) -> None:
        if self._block_updates or not self.current_groups or not self.canvas:
            return
        for grp in list(self.current_groups):
            self.canvas.delete_group(grp)

