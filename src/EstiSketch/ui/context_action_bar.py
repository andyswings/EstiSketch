"""GTK4 floating Contextual Action Bar overlay for the 2D drafting canvas."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from .context_actions import (  # noqa: E402
    ContextActionSpec,
    ContextBarState,
    resolve_context_actions,
)

_BAR_CSS = """
.context-action-bar {
    background-color: @theme_bg_color;
    color: @theme_fg_color;
    border: 1px solid @borders;
    border-radius: 10px;
    box-shadow: 0 3px 12px rgba(0, 0, 0, 0.22);
    padding: 4px 8px;
}

.context-action-bar button.flat {
    color: @theme_fg_color;
}

.context-action-bar button.flat:hover {
    background-color: alpha(@theme_fg_color, 0.10);
}

.context-action-badge {
    color: @theme_fg_color;
    font-weight: 700;
    font-size: 12px;
    opacity: 0.85;
    padding-left: 4px;
    padding-right: 4px;
}
"""
_INSTALLED_CSS_DISPLAYS: set[Gdk.Display] = set()


def _ensure_bar_css(display: Gdk.Display | None) -> None:
    """Install Contextual Action Bar CSS once per GDK display."""
    if display is None or display in _INSTALLED_CSS_DISPLAYS:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_BAR_CSS)
    else:
        provider.load_from_data(_BAR_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _INSTALLED_CSS_DISPLAYS.add(display)


class ContextActionBar(Gtk.Box):
    """Floating top-of-canvas pill surfacing active tool and selection actions.

    Automatically hides itself when the current tool mode and selection have no
    relevant contextual actions so the 2D drafting area stays uncluttered.
    """

    def __init__(
        self,
        canvas: object,
        *,
        on_activate_tool: Callable[[str], None] | None = None,
    ) -> None:
        """Create a contextual action pill bound to ``canvas`` signals.

        Args:
            canvas: Host ``CanvasArea`` widget emitting selection, content, config,
                and tool-state signals.
            on_activate_tool: Optional callback for actions that switch tool modes
                through the host toolbar so toggle states stay synchronized.
        """
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._canvas = canvas
        self._on_activate_tool = on_activate_tool
        self._signal_ids: list[int] = []
        self._refresh_source_id: int | None = None
        self._action_buttons: dict[str, Gtk.Widget] = {}
        self._inline_length_entry: Gtk.Entry | None = None
        self._syncing_inline_entry: bool = False
        self.current_state: ContextBarState = ContextBarState(badge="", actions=())

        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.START)
        # Clear the 20px top ruler and left edge cleanly inside the canvas overlay.
        self.set_margin_top(28)
        self.set_margin_start(28)
        self.set_margin_end(12)
        self.add_css_class("context-action-bar")

        _ensure_bar_css(self.get_display() or Gdk.Display.get_default())
        self.connect("realize", lambda _w: _ensure_bar_css(self.get_display()))
        self.connect("destroy", self._on_destroy)

        connect_fn = getattr(canvas, "connect", None)
        if callable(connect_fn):
            for sig_name in (
                "selection-changed",
                "content-changed",
                "config-changed",
                "tool-state-changed",
            ):
                try:
                    hid = int(connect_fn(sig_name, self._on_canvas_signal))
                    self._signal_ids.append(hid)
                except TypeError:
                    continue

        self.refresh()

    def _on_canvas_signal(self, *_args: object) -> None:
        self.schedule_refresh()

    def _on_destroy(self, *_args: object) -> None:
        if self._refresh_source_id is not None:
            GLib.source_remove(self._refresh_source_id)
            self._refresh_source_id = None
        disconnect_fn = getattr(self._canvas, "disconnect", None)
        if callable(disconnect_fn):
            for hid in self._signal_ids:
                disconnect_fn(hid)
        self._signal_ids.clear()

    def schedule_refresh(self) -> None:
        """Coalesce rapid canvas signal bursts into one idle UI rebuild."""
        if self._refresh_source_id is not None:
            return
        self._refresh_source_id = GLib.idle_add(self._run_scheduled_refresh)

    def _run_scheduled_refresh(self) -> bool:
        self._refresh_source_id = None
        self.refresh()
        return bool(GLib.SOURCE_REMOVE)

    def _clear_children(self) -> None:
        child = self.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.remove(child)
            child = nxt
        self._action_buttons.clear()

    def _make_action_widget(self, spec: ContextActionSpec) -> Gtk.Widget:
        if spec.is_toggle:
            btn: Gtk.Button = Gtk.ToggleButton(label=spec.label)
            btn.set_active(spec.active)
        else:
            btn = Gtk.Button(label=spec.label)

        if spec.style == "suggested":
            btn.add_css_class("suggested-action")
        elif spec.style == "destructive":
            btn.add_css_class("destructive-action")
        elif not spec.active:
            btn.add_css_class("flat")

        tooltip = f"{spec.tooltip} ({spec.shortcut})" if spec.shortcut else spec.tooltip
        btn.set_tooltip_text(tooltip)
        btn.set_sensitive(spec.enabled)
        if spec.action_id == "wall_draw.exact_length":
            btn.connect("clicked", self._on_focus_inline_length_clicked)
        else:
            btn.connect("clicked", self._on_action_clicked, spec.callback)
        return btn

    def _on_focus_inline_length_clicked(self, _btn: Gtk.Widget) -> None:
        if self._inline_length_entry is not None:
            self._inline_length_entry.grab_focus()
        else:
            fn = getattr(self._canvas, "enter_wall_length", None)
            if callable(fn):
                fn()

    def _on_inline_length_changed(self, entry: Gtk.Entry) -> None:
        if self._syncing_inline_entry:
            return
        state = getattr(self._canvas, "inline_measure", None)
        if state is not None:
            state.buffer = entry.get_text()
            state.error = ""
            queue_fn = getattr(self._canvas, "queue_draw", None)
            if callable(queue_fn):
                queue_fn()

    def _on_inline_length_submit(self, *_args: object) -> None:
        entry = self._inline_length_entry
        if entry is None:
            return
        apply_fn = getattr(self._canvas, "apply_inline_measurement", None)
        if not callable(apply_fn):
            return
        if bool(apply_fn(entry.get_text())):
            grab_fn = getattr(self._canvas, "grab_focus", None)
            if callable(grab_fn):
                grab_fn()
        else:
            entry.add_css_class("error")
            entry.grab_focus()

    def _on_action_clicked(
        self,
        _btn: Gtk.Widget,
        callback: Callable[[], None],
    ) -> None:
        callback()
        self.schedule_refresh()

    def refresh(self) -> ContextBarState:
        """Synchronously rebuild the bar from current canvas tool and selection state."""
        state = resolve_context_actions(
            self._canvas,
            on_activate_tool=self._on_activate_tool,
        )
        self.current_state = state
        self._clear_children()

        if not state.visible:
            self.set_visible(False)
            return state

        if state.badge:
            badge_lbl = Gtk.Label(label=state.badge)
            badge_lbl.add_css_class("context-action-badge")
            self.append(badge_lbl)
            self.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))

        rendered_any = False
        for spec in state.actions:
            if spec.separator_before and rendered_any:
                self.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))
            widget = self._make_action_widget(spec)
            self.append(widget)
            self._action_buttons[spec.action_id] = widget
            rendered_any = True

        self._inline_length_entry = None
        inline_active_fn = getattr(self._canvas, "is_inline_measurement_active", None)
        if callable(inline_active_fn) and bool(inline_active_fn()):
            if rendered_any:
                self.append(Gtk.Separator.new(Gtk.Orientation.VERTICAL))
            entry = Gtk.Entry()
            entry.set_width_chars(13)
            from ..measurement_utils import (  # noqa: PLC0415
                UNITS_CENTIMETERS,
                UNITS_METERS,
                get_unit_system,
                is_metric,
            )

            if is_metric():
                us = get_unit_system()
                if us == UNITS_METERS:
                    placeholder = "Length (e.g. 3.5 m)"
                elif us == UNITS_CENTIMETERS:
                    placeholder = "Length (e.g. 350 cm)"
                else:
                    placeholder = "Length (e.g. 3500 mm)"
            else:
                placeholder = 'Length (e.g. 12\' 6")'
            entry.set_placeholder_text(placeholder)
            inline_state = getattr(self._canvas, "inline_measure", None)
            if inline_state is not None:
                self._syncing_inline_entry = True
                try:
                    entry.set_text(str(getattr(inline_state, "buffer", "") or ""))
                finally:
                    self._syncing_inline_entry = False
                if getattr(inline_state, "error", ""):
                    entry.add_css_class("error")
            entry.connect("changed", self._on_inline_length_changed)
            entry.connect("activate", self._on_inline_length_submit)
            self.append(entry)
            self._inline_length_entry = entry

            apply_btn = Gtk.Button(label="Apply")
            apply_btn.add_css_class("flat")
            apply_btn.set_tooltip_text("Apply typed length to the active segment (Enter)")
            apply_btn.connect("clicked", self._on_inline_length_submit)
            self.append(apply_btn)

        self.set_visible(True)
        return state
