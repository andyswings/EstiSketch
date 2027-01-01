"""Zero-chrome GTK4 global Command Palette dialog (``Ctrl+K``)."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from ..plugins.api import CommandSpec  # noqa: E402
from .command_registry import CommandMatch, filter_commands  # noqa: E402

_PALETTE_CSS = """
.command-palette-window {
    background-color: transparent;
}

.command-palette-card {
    background-color: @theme_bg_color;
    color: @theme_fg_color;
    border: 1px solid @borders;
    border-radius: 12px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.28);
}

.command-palette-entry {
    font-size: 14px;
    padding: 8px 10px;
}

.command-palette-list {
    background-color: transparent;
}

.command-palette-row {
    padding: 6px 10px;
    border-radius: 6px;
}

.command-palette-title {
    font-weight: 600;
    font-size: 13px;
}

.command-palette-desc {
    font-size: 11px;
    opacity: 0.72;
}

.command-palette-category {
    font-size: 10px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 999px;
    background-color: alpha(@theme_selected_bg_color, 0.18);
    color: @theme_fg_color;
}

.command-palette-category-context {
    background-color: alpha(@theme_selected_bg_color, 0.30);
}

.command-palette-shortcut {
    font-family: monospace;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 6px;
    border-radius: 5px;
    border: 1px solid @borders;
    background-color: alpha(@theme_fg_color, 0.08);
}

.command-palette-footer {
    font-size: 11px;
    opacity: 0.72;
    padding: 6px 12px;
}

.command-palette-section-header {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.04em;
    opacity: 0.65;
    padding: 6px 10px 2px 10px;
}

.command-palette-star {
    min-width: 24px;
    min-height: 24px;
    padding: 0 4px;
    opacity: 0.5;
}

.command-palette-star-active {
    opacity: 1.0;
    color: @warning_color;
}
"""
_INSTALLED_CSS_DISPLAYS: set[Gdk.Display] = set()
_MAX_VISIBLE_ROWS: int = 80


def _ensure_palette_css(display: Gdk.Display | None) -> None:
    """Install Command Palette CSS once per GDK display."""
    if display is None or display in _INSTALLED_CSS_DISPLAYS:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_PALETTE_CSS)
    else:
        provider.load_from_data(_PALETTE_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _INSTALLED_CSS_DISPLAYS.add(display)


class CommandPaletteDialog(Gtk.Window):
    """Zero-chrome floating searchable palette for tools, actions, settings, and plugins.

    Provides instant multi-token fuzzy filtering, inline keyboard shortcut badges,
    full keyboard navigation (``↑``/``↓``/``PgUp``/``PgDn``/``Enter``/``Esc``),
    and single-click execution.
    """

    def __init__(
        self,
        parent: Gtk.Window | None,
        commands: Sequence[CommandSpec],
        *,
        recent_ids: Sequence[str] = (),
        favorite_ids: Sequence[str] = (),
        on_toggle_favorite: Callable[[CommandSpec], bool] | None = None,
        on_executed: Callable[[CommandSpec], None] | None = None,
    ) -> None:
        """Create a zero-chrome Command Palette modal transient for ``parent``.

        Args:
            parent: Host application window.
            commands: Full live command catalog resolved for the current app state.
            recent_ids: Recently executed command IDs ordered most-recent first.
            favorite_ids: Pinned favorite command IDs ordered most-important first.
            on_toggle_favorite: Optional callback invoked when toggling a favorite star.
            on_executed: Optional callback notified after a command executes.
        """
        super().__init__(
            transient_for=parent,
            modal=True,
            decorated=False,
            resizable=False,
        )
        self.set_title("Command Palette")
        self.set_default_size(580, 440)
        self.add_css_class("command-palette-window")

        self._commands: tuple[CommandSpec, ...] = tuple(commands)
        self._recent_ids: tuple[str, ...] = tuple(recent_ids)
        self._favorite_ids: list[str] = list(favorite_ids)
        self._on_toggle_favorite = on_toggle_favorite
        self._on_executed = on_executed
        self._matches: list[CommandMatch] = []
        self._rows: list[Gtk.ListBoxRow] = []
        self._row_commands: dict[Gtk.ListBoxRow, CommandSpec] = {}
        self._closed: bool = False

        _ensure_palette_css(self.get_display() or Gdk.Display.get_default())
        self.connect("realize", lambda _w: _ensure_palette_css(self.get_display()))

        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        card.add_css_class("command-palette-card")
        card.set_hexpand(True)
        card.set_vexpand(True)
        self.set_child(card)

        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        search_box.set_margin_start(10)
        search_box.set_margin_end(10)
        search_box.set_margin_top(10)
        search_box.set_margin_bottom(8)

        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_hexpand(True)
        self._search_entry.set_placeholder_text(
            "Type a command, tool, setting, or plugin action..."
        )
        self._search_entry.add_css_class("command-palette-entry")
        self._search_entry.connect("search-changed", self._on_search_changed)
        self._search_entry.connect("activate", lambda _e: self.activate_selected())
        search_box.append(self._search_entry)

        close_btn = Gtk.Button.new_from_icon_name("window-close-symbolic")
        close_btn.add_css_class("flat")
        close_btn.set_tooltip_text("Close (Esc)")
        close_btn.connect("clicked", lambda _b: self.close_palette())
        search_box.append(close_btn)
        card.append(search_box)

        card.append(Gtk.Separator.new(Gtk.Orientation.HORIZONTAL))

        self._scrolled = Gtk.ScrolledWindow()
        self._scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._scrolled.set_hexpand(True)
        self._scrolled.set_vexpand(True)
        self._scrolled.set_min_content_height(320)
        self._scrolled.set_max_content_height(360)

        self._list_box = Gtk.ListBox()
        self._list_box.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._list_box.set_activate_on_single_click(True)
        self._list_box.add_css_class("command-palette-list")
        self._list_box.set_margin_start(6)
        self._list_box.set_margin_end(6)
        self._list_box.set_margin_top(6)
        self._list_box.set_margin_bottom(6)
        self._list_box.connect("row-activated", self._on_row_activated)
        self._scrolled.set_child(self._list_box)
        card.append(self._scrolled)

        card.append(Gtk.Separator.new(Gtk.Orientation.HORIZONTAL))

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class("command-palette-footer")

        hint_text = (
            "↑↓ Navigate · Enter Run · Ctrl+D Pin · Esc Close"
            if self._on_toggle_favorite is not None
            else "↑↓ Navigate · Enter Run · Esc Close"
        )
        hint_lbl = Gtk.Label(label=hint_text)
        hint_lbl.set_xalign(0.0)
        hint_lbl.set_hexpand(True)
        footer.append(hint_lbl)

        self._count_label = Gtk.Label(label="")
        self._count_label.set_xalign(1.0)
        footer.append(self._count_label)
        card.append(footer)

        key_ctrl = Gtk.EventControllerKey.new()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        self.connect("map", self._on_map)
        self._rebuild_list("")

    def _on_map(self, *_args: object) -> None:
        self._search_entry.grab_focus()

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._rebuild_list(entry.get_text())

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        if keyval == Gdk.KEY_Escape or (ctrl and keyval in (Gdk.KEY_k, Gdk.KEY_K)):
            self.close_palette()
            return True
        if keyval == Gdk.KEY_Down or (ctrl and keyval in (Gdk.KEY_n, Gdk.KEY_N)):
            self.move_selection(1)
            return True
        if keyval == Gdk.KEY_Up or (ctrl and keyval in (Gdk.KEY_p, Gdk.KEY_P)):
            self.move_selection(-1)
            return True
        if keyval == Gdk.KEY_Page_Down:
            self.move_selection(6)
            return True
        if keyval == Gdk.KEY_Page_Up:
            self.move_selection(-6)
            return True
        if ctrl and keyval in (Gdk.KEY_d, Gdk.KEY_D) and self._on_toggle_favorite is not None:
            self.toggle_selected_favorite()
            return True
        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.activate_selected()
            return True
        return False

    def _clear_rows(self) -> None:
        child = self._list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self._list_box.remove(child)
            child = nxt
        self._rows.clear()
        self._row_commands.clear()

    def _make_row(self, match: CommandMatch) -> Gtk.ListBoxRow:
        cmd = match.command
        row = Gtk.ListBoxRow()
        row.set_activatable(cmd.enabled)
        row.set_selectable(cmd.enabled)
        row.set_sensitive(cmd.enabled)

        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hbox.add_css_class("command-palette-row")

        cat_text = cmd.context if cmd.category == "Contextual" and cmd.context else cmd.category
        cat_lbl = Gtk.Label(label=cat_text)
        cat_lbl.add_css_class("command-palette-category")
        if cmd.category == "Contextual":
            cat_lbl.add_css_class("command-palette-category-context")
        cat_lbl.set_valign(Gtk.Align.CENTER)
        hbox.append(cat_lbl)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        text_box.set_hexpand(True)

        title_lbl = Gtk.Label(label=cmd.label)
        title_lbl.add_css_class("command-palette-title")
        title_lbl.set_xalign(0.0)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        text_box.append(title_lbl)

        if cmd.description:
            desc_lbl = Gtk.Label(label=cmd.description)
            desc_lbl.add_css_class("command-palette-desc")
            desc_lbl.set_xalign(0.0)
            desc_lbl.set_ellipsize(Pango.EllipsizeMode.END)
            text_box.append(desc_lbl)

        hbox.append(text_box)

        if cmd.shortcut:
            sc_lbl = Gtk.Label(label=cmd.shortcut)
            sc_lbl.add_css_class("command-palette-shortcut")
            sc_lbl.set_valign(Gtk.Align.CENTER)
            hbox.append(sc_lbl)

        if self._on_toggle_favorite is not None:
            star_btn = Gtk.Button(label="★" if match.is_favorite else "☆")
            star_btn.add_css_class("flat")
            star_btn.add_css_class("command-palette-star")
            if match.is_favorite:
                star_btn.add_css_class("command-palette-star-active")
            star_btn.set_valign(Gtk.Align.CENTER)
            star_btn.set_tooltip_text("Pin / unpin favorite (Ctrl+D)")
            star_btn.connect(
                "clicked",
                lambda _b, c=cmd: self.toggle_favorite_for_command(c),
            )
            hbox.append(star_btn)

        row.set_child(hbox)
        return row

    def _make_section_header(self, text: str) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_selectable(False)
        lbl = Gtk.Label(label=text)
        lbl.add_css_class("command-palette-section-header")
        lbl.set_xalign(0.0)
        row.set_child(lbl)
        return row

    def _rebuild_list(self, query: str) -> None:
        self._clear_rows()
        all_matches = filter_commands(
            self._commands,
            query,
            recent_ids=self._recent_ids,
            favorite_ids=self._favorite_ids,
        )
        self._matches = all_matches[:_MAX_VISIBLE_ROWS]

        if not self._matches:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_activatable(False)
            empty_row.set_selectable(False)
            empty_lbl = Gtk.Label(label="No matching commands")
            empty_lbl.add_css_class("dim-label")
            empty_lbl.set_margin_top(24)
            empty_lbl.set_margin_bottom(24)
            empty_row.set_child(empty_lbl)
            self._list_box.append(empty_row)
            self._count_label.set_text("0 commands")
            return

        show_sections = (not query.strip()) and any(m.is_favorite for m in self._matches)
        added_fav_hdr = False
        added_all_hdr = False
        for match in self._matches:
            if show_sections and match.is_favorite and not added_fav_hdr:
                self._list_box.append(self._make_section_header("★ PINNED FAVORITES"))
                added_fav_hdr = True
            elif show_sections and not match.is_favorite and not added_all_hdr:
                self._list_box.append(self._make_section_header("ALL COMMANDS"))
                added_all_hdr = True
            row = self._make_row(match)
            self._list_box.append(row)
            self._rows.append(row)
            self._row_commands[row] = match.command

        self._list_box.select_row(self._rows[0])
        total = len(all_matches)
        shown = len(self._matches)
        if total > shown:
            self._count_label.set_text(f"Showing {shown} of {total} commands")
        else:
            noun = "command" if total == 1 else "commands"
            self._count_label.set_text(f"{total} {noun}")

    def _scroll_selected_into_view(self, index: int) -> None:
        if not self._rows:
            return
        vadj = self._scrolled.get_vadjustment()
        if vadj is None:
            return
        upper = vadj.get_upper()
        page_size = vadj.get_page_size()
        if upper <= page_size or len(self._rows) <= 1:
            return
        fraction = index / max(1, len(self._rows) - 1)
        target = fraction * max(0.0, upper - page_size)
        vadj.set_value(target)

    def set_query(self, query: str) -> None:
        """Set the search entry text programmatically and update the filtered list."""
        self._search_entry.set_text(query)
        self._rebuild_list(query)

    def get_visible_command_ids(self) -> list[str]:
        """Return ordered ``command_id``s currently displayed in the palette."""
        return [match.command.command_id for match in self._matches]

    def get_selected_command_id(self) -> str | None:
        """Return the currently highlighted ``command_id``, or ``None`` if empty."""
        row = self._list_box.get_selected_row()
        if row is None or row not in self._row_commands:
            return None
        return self._row_commands[row].command_id

    def move_selection(self, delta: int) -> None:
        """Move the highlighted row by ``delta`` positions within the visible list."""
        if not self._rows:
            return
        current = self._list_box.get_selected_row()
        try:
            idx = self._rows.index(current) if current is not None else 0
        except ValueError:
            idx = 0
        new_idx = max(0, min(len(self._rows) - 1, idx + delta))
        self._list_box.select_row(self._rows[new_idx])
        self._scroll_selected_into_view(new_idx)

    def toggle_favorite_for_command(self, cmd: CommandSpec) -> bool:
        """Toggle pinned favorite state for ``cmd`` and refresh the palette list."""
        if self._on_toggle_favorite is None:
            return False
        now_fav = bool(self._on_toggle_favorite(cmd))
        cid = cmd.command_id
        if now_fav:
            self._favorite_ids = [cid] + [fid for fid in self._favorite_ids if fid != cid]
        else:
            self._favorite_ids = [fid for fid in self._favorite_ids if fid != cid]
        self._rebuild_list(self._search_entry.get_text())
        return now_fav

    def toggle_selected_favorite(self) -> bool:
        """Toggle pinned favorite state for the currently highlighted row."""
        row = self._list_box.get_selected_row()
        if row is None or row not in self._row_commands:
            return False
        return self.toggle_favorite_for_command(self._row_commands[row])

    def _execute_command(self, cmd: CommandSpec) -> bool:
        if not cmd.enabled or self._closed:
            return False
        self.close_palette()
        if self._on_executed is not None:
            self._on_executed(cmd)
        cmd.callback()
        return True

    def activate_selected(self) -> bool:
        """Close the palette and execute the currently highlighted command."""
        row = self._list_box.get_selected_row()
        if row is None or row not in self._row_commands:
            return False
        return self._execute_command(self._row_commands[row])

    def _on_row_activated(
        self,
        _list_box: Gtk.ListBox,
        row: Gtk.ListBoxRow | None,
    ) -> None:
        if row is None or row not in self._row_commands:
            return
        cmd = self._row_commands[row]
        # Defer execution one tick after closing when triggered via pointer click so
        # modal child dialogs opened by the command do not race with palette teardown.
        if self._closed or not cmd.enabled:
            return
        self.close_palette()
        if self._on_executed is not None:
            self._on_executed(cmd)
        GLib.idle_add(lambda: (cmd.callback(), bool(GLib.SOURCE_REMOVE))[1])

    def close_palette(self) -> None:
        """Close and destroy the Command Palette window cleanly."""
        if self._closed:
            return
        self._closed = True
        self.close()
