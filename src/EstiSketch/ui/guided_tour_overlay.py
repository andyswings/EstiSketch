"""Non-blocking GTK4 + Cairo Guided Tour overlay anchored to live UI widgets."""

from __future__ import annotations

import math
from typing import Callable
import weakref

import cairo
import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..guided_tour import (  # noqa: E402
    CalloutPlacement,
    GUIDED_TOUR_STEPS,
    GuidedTourController,
    Rect,
    TourStep,
    compute_callout_geometry,
    snapshot_from_workspace,
)

_INSTALLED_CSS_DISPLAYS: weakref.WeakSet[Gdk.Display] = weakref.WeakSet()

_TOUR_CSS = b"""
.guided-tour-card {
    background-color: #1e242b;
    background-image: none;
    color: #f2f5f8;
    border-radius: 12px;
    border: 1px solid rgba(122, 179, 255, 0.50);
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.45);
    padding: 14px 16px 12px 16px;
}
.guided-tour-card label {
    color: #f2f5f8;
}
.guided-tour-step-pill {
    font-size: 11px;
    font-weight: 700;
    color: #9bc4ff;
    background-color: rgba(75, 148, 255, 0.22);
    border-radius: 6px;
    padding: 2px 8px;
}
.guided-tour-dot {
    background-color: rgba(255, 255, 255, 0.22);
    border-radius: 999px;
    min-width: 7px;
    min-height: 7px;
}
.guided-tour-dot-active {
    background-color: #4b94ff;
    min-width: 16px;
}
.guided-tour-dot-done {
    background-color: #4ade80;
}
.guided-tour-title {
    font-size: 15px;
    font-weight: 700;
    color: #ffffff;
}
.guided-tour-body {
    font-size: 12.5px;
    color: #d6dee8;
}
.guided-tour-close-btn {
    background-color: transparent;
    background-image: none;
    color: #aeb9c7;
    border: none;
    border-radius: 999px;
    min-width: 24px;
    min-height: 24px;
    padding: 2px;
}
.guided-tour-close-btn:hover {
    background-color: rgba(255, 255, 255, 0.12);
    color: #ffffff;
}
.guided-tour-try-box {
    background-color: rgba(75, 148, 255, 0.14);
    border: 1px solid rgba(75, 148, 255, 0.38);
    border-radius: 8px;
    padding: 8px 10px;
}
.guided-tour-try-done {
    background-color: rgba(74, 222, 128, 0.16);
    border: 1px solid rgba(74, 222, 128, 0.48);
    border-radius: 8px;
    padding: 8px 10px;
}
.guided-tour-try-label {
    font-size: 12px;
    color: #dbeafe;
}
.guided-tour-done-label {
    font-size: 12px;
    font-weight: 600;
    color: #bbf7d0;
}
.guided-tour-helper-btn {
    background-color: rgba(75, 148, 255, 0.24);
    background-image: none;
    color: #e8f1ff;
    border: 1px solid rgba(122, 179, 255, 0.48);
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 11.5px;
}
.guided-tour-helper-btn:hover {
    background-color: rgba(75, 148, 255, 0.38);
}
.guided-tour-link-btn {
    background-color: rgba(255, 255, 255, 0.07);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 11.5px;
}
.guided-tour-link-btn:hover {
    background-color: rgba(255, 255, 255, 0.14);
}
.guided-tour-skip-btn {
    background-color: transparent;
    background-image: none;
    color: #9aa7b8;
    border: none;
    padding: 5px 6px;
    font-size: 12px;
}
.guided-tour-skip-btn:hover {
    color: #f2f5f8;
}
.guided-tour-back-btn {
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    color: #f2f5f8;
    border: 1px solid rgba(255, 255, 255, 0.18);
    border-radius: 7px;
    padding: 5px 12px;
    font-size: 12px;
}
.guided-tour-back-btn:hover {
    background-color: rgba(255, 255, 255, 0.15);
}
.guided-tour-next-btn {
    background-color: #3b82f6;
    background-image: none;
    color: #ffffff;
    border: 1px solid #60a5fa;
    border-radius: 7px;
    padding: 5px 14px;
    font-size: 12px;
    font-weight: 600;
}
.guided-tour-next-btn:hover {
    background-color: #2563eb;
}
"""

_CARD_WIDTH = 360
_ARROW_HALF_BASE = 9.0
_ARROW_LEN = 11.0


def _ensure_tour_css(display: Gdk.Display | None) -> None:
    """Register dark-card Guided Tour CSS once per GDK display."""
    if display is None or display in _INSTALLED_CSS_DISPLAYS:
        return
    provider = Gtk.CssProvider()
    if hasattr(provider, "load_from_string"):
        provider.load_from_string(_TOUR_CSS.decode("utf-8"))
    else:
        provider.load_from_data(_TOUR_CSS)
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
    )
    _INSTALLED_CSS_DISPLAYS.add(display)


def _rounded_rect_path(
    cr: cairo.Context,
    x: float,
    y: float,
    w: float,
    h: float,
    radius: float,
) -> None:
    r = max(0.0, min(radius, w * 0.5, h * 0.5))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi * 0.5, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi * 0.5)
    cr.arc(x + r, y + h - r, r, math.pi * 0.5, math.pi)
    cr.arc(x + r, y + r, r, math.pi, math.pi * 1.5)
    cr.close_path()


class GuidedTourOverlay:
    """Non-blocking anchored callout tour rendered inside a main window ``Gtk.Overlay``."""

    def __init__(
        self,
        window_overlay: Gtk.Overlay,
        *,
        canvas: object = None,
        resolve_target: Callable[[str], Gtk.Widget | None] | None = None,
        ensure_target_visible: Callable[[str], None] | None = None,
        get_view_mode: Callable[[], str] | None = None,
        on_helper_action: Callable[[str], None] | None = None,
        on_complete: Callable[[], None] | None = None,
        on_skip: Callable[[], None] | None = None,
        on_open_sample: Callable[[], None] | None = None,
        on_video_tutorials: Callable[[], None] | None = None,
        steps: tuple[TourStep, ...] = GUIDED_TOUR_STEPS,
    ) -> None:
        """Create and mount the hidden Guided Tour overlay onto ``window_overlay``."""
        self.overlay = window_overlay
        self.canvas = canvas
        self._resolve_target = resolve_target
        self._ensure_target_visible = ensure_target_visible
        self._get_view_mode = get_view_mode or (lambda: "2d")
        self._on_helper_action = on_helper_action
        self._on_complete = on_complete
        self._on_skip = on_skip
        self._on_open_sample = on_open_sample
        self._on_video_tutorials = on_video_tutorials

        self.controller = GuidedTourController(steps=steps)
        self._target_rect: Rect | None = None
        self._placement: CalloutPlacement = CalloutPlacement(24.0, 24.0, "none", 0.0)
        self._canvas_signal_ids: list[int] = []
        self._reposition_idle_id: int | None = None
        self._destroyed: bool = False

        _ensure_tour_css(window_overlay.get_display() or Gdk.Display.get_default())

        # Non-targeting highlight ring & arrow layer (no full-screen dim backdrop)
        self.highlight_area = Gtk.DrawingArea()
        self.highlight_area.set_hexpand(True)
        self.highlight_area.set_vexpand(True)
        self.highlight_area.set_can_target(False)
        self.highlight_area.set_focusable(False)
        self.highlight_area.set_visible(False)
        self.highlight_area.set_draw_func(self._draw_highlight)
        self.highlight_area.connect("resize", lambda *_a: self._schedule_reposition())
        self.overlay.add_overlay(self.highlight_area)
        if hasattr(self.overlay, "set_measure_overlay"):
            self.overlay.set_measure_overlay(self.highlight_area, False)

        # Compact floating callout card (clicks outside pass straight through)
        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.card.add_css_class("guided-tour-card")
        self.card.set_halign(Gtk.Align.START)
        self.card.set_valign(Gtk.Align.START)
        self.card.set_size_request(_CARD_WIDTH, -1)
        self.card.set_visible(False)

        self._build_card_ui()

        self.overlay.add_overlay(self.card)
        if hasattr(self.overlay, "set_measure_overlay"):
            self.overlay.set_measure_overlay(self.card, False)

    def _build_card_ui(self) -> None:
        """Construct internal card widgets once and update them per step."""
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.step_pill = Gtk.Label(label="Step 1 of 8")
        self.step_pill.add_css_class("guided-tour-step-pill")
        header.append(self.step_pill)

        self._dots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._dots_box.set_valign(Gtk.Align.CENTER)
        self._dots: list[Gtk.Box] = []
        for _ in self.controller.steps:
            dot = Gtk.Box()
            dot.add_css_class("guided-tour-dot")
            self._dots_box.append(dot)
            self._dots.append(dot)
        header.append(self._dots_box)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        header.append(spacer)

        self.close_btn = Gtk.Button()
        self.close_btn.add_css_class("guided-tour-close-btn")
        self.close_btn.set_icon_name("window-close-symbolic")
        self.close_btn.set_tooltip_text("Skip Tour")
        self.close_btn.connect("clicked", lambda _b: self.skip())
        header.append(self.close_btn)
        self.card.append(header)

        self.title_lbl = Gtk.Label(xalign=0.0)
        self.title_lbl.add_css_class("guided-tour-title")
        self.title_lbl.set_wrap(True)
        self.title_lbl.set_max_width_chars(38)
        self.card.append(self.title_lbl)

        self.body_lbl = Gtk.Label(xalign=0.0)
        self.body_lbl.add_css_class("guided-tour-body")
        self.body_lbl.set_wrap(True)
        self.body_lbl.set_max_width_chars(44)
        self.card.append(self.body_lbl)

        # Optional "Try it" section
        self.try_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.try_box.add_css_class("guided-tour-try-box")
        self.try_lbl = Gtk.Label(xalign=0.0)
        self.try_lbl.add_css_class("guided-tour-try-label")
        self.try_lbl.set_wrap(True)
        self.try_lbl.set_max_width_chars(40)
        self.try_box.append(self.try_lbl)

        self.helper_btn = Gtk.Button(label="")
        self.helper_btn.add_css_class("guided-tour-helper-btn")
        self.helper_btn.set_halign(Gtk.Align.START)
        self.helper_btn.connect("clicked", self._on_helper_clicked)
        self.try_box.append(self.helper_btn)
        self.card.append(self.try_box)

        # Final-step quick links
        self.links_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.sample_btn = Gtk.Button(label="Explore a Sample House")
        self.sample_btn.add_css_class("guided-tour-link-btn")
        self.sample_btn.set_hexpand(True)
        self.sample_btn.connect("clicked", self._on_sample_clicked)
        self.links_row.append(self.sample_btn)

        self.video_btn = Gtk.Button(label="Watch Video Tutorials")
        self.video_btn.add_css_class("guided-tour-link-btn")
        self.video_btn.set_hexpand(True)
        self.video_btn.connect("clicked", self._on_video_clicked)
        self.links_row.append(self.video_btn)
        self.card.append(self.links_row)

        # Footer controls
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.skip_btn = Gtk.Button(label="Skip Tour")
        self.skip_btn.add_css_class("guided-tour-skip-btn")
        self.skip_btn.connect("clicked", lambda _b: self.skip())
        footer.append(self.skip_btn)

        f_spacer = Gtk.Box()
        f_spacer.set_hexpand(True)
        footer.append(f_spacer)

        self.back_btn = Gtk.Button(label="Back")
        self.back_btn.add_css_class("guided-tour-back-btn")
        self.back_btn.connect("clicked", lambda _b: self.prev_step())
        footer.append(self.back_btn)

        self.next_btn = Gtk.Button(label="Next")
        self.next_btn.add_css_class("guided-tour-next-btn")
        self.next_btn.connect("clicked", lambda _b: self.next_step())
        footer.append(self.next_btn)
        self.card.append(footer)

    def _current_snapshot(self):
        return snapshot_from_workspace(self.canvas, self._get_view_mode())

    def _connect_canvas_signals(self) -> None:
        self._disconnect_canvas_signals()
        if self.canvas is None or not hasattr(self.canvas, "connect"):
            return
        for sig_name in ("content-changed", "selection-changed"):
            try:
                hid = self.canvas.connect(sig_name, self._on_workspace_changed)
                self._canvas_signal_ids.append(int(hid))
            except (TypeError, ValueError):
                continue

    def _disconnect_canvas_signals(self) -> None:
        if self.canvas is None or not hasattr(self.canvas, "disconnect"):
            self._canvas_signal_ids.clear()
            return
        for hid in self._canvas_signal_ids:
            try:
                self.canvas.disconnect(hid)
            except (TypeError, ValueError):
                pass
        self._canvas_signal_ids.clear()

    def _on_workspace_changed(self, *_args: object) -> None:
        if not self.controller.active or self._destroyed:
            return
        if self.controller.evaluate_progress(self._current_snapshot()):
            self._refresh_try_it_ui()
            self._schedule_reposition()

    def notify_view_mode(self, mode: str) -> None:
        """Notify the active tour that the workspace view mode changed."""
        if not self.controller.active or self._destroyed:
            return
        snap = snapshot_from_workspace(self.canvas, mode)
        if self.controller.evaluate_progress(snap):
            self._refresh_try_it_ui()
        self._schedule_reposition()

    def start(self) -> TourStep:
        """Start (or restart) the Guided Tour from Step 1."""
        step = self.controller.start(self._current_snapshot())
        self._connect_canvas_signals()
        self.highlight_area.set_visible(True)
        self.card.set_visible(True)
        self._render_step(step)
        return step

    def next_step(self) -> None:
        """Advance to the next step or finish on the final step."""
        if not self.controller.active:
            return
        if self.controller.is_last_step:
            self.finish()
            return
        step = self.controller.next_step(self._current_snapshot())
        if step is not None:
            self._render_step(step)

    def prev_step(self) -> None:
        """Return to the previous step."""
        if not self.controller.active or self.controller.is_first_step:
            return
        step = self.controller.prev_step(self._current_snapshot())
        self._render_step(step)

    def skip(self) -> None:
        """Dismiss the tour immediately and signal startup opt-out."""
        if not self.controller.active:
            return
        self.controller.skip()
        self._hide_overlay()
        if callable(self._on_skip):
            self._on_skip()

    def finish(self) -> None:
        """Finish the tour cleanly on the final step and signal startup opt-out."""
        if not self.controller.active:
            return
        self.controller.finish()
        self._hide_overlay()
        if callable(self._on_complete):
            self._on_complete()

    def _hide_overlay(self) -> None:
        self._disconnect_canvas_signals()
        if self._reposition_idle_id is not None:
            GLib.source_remove(self._reposition_idle_id)
            self._reposition_idle_id = None
        self.highlight_area.set_visible(False)
        self.card.set_visible(False)
        self._target_rect = None

    def cleanup(self) -> None:
        """Detach signal handlers and remove overlay widgets safely on shutdown."""
        if self._destroyed:
            return
        self._destroyed = True
        self.controller.active = False
        self._hide_overlay()
        for widget in (self.highlight_area, self.card):
            try:
                self.overlay.remove_overlay(widget)
            except (TypeError, RuntimeError):
                pass

    def _on_helper_clicked(self, _btn: Gtk.Button) -> None:
        action_id = self.controller.current_step.helper_action_id
        if action_id and callable(self._on_helper_action):
            self._on_helper_action(action_id)
            self._schedule_reposition()

    def _on_sample_clicked(self, _btn: Gtk.Button) -> None:
        self.finish()
        if callable(self._on_open_sample):
            self._on_open_sample()

    def _on_video_clicked(self, _btn: Gtk.Button) -> None:
        if callable(self._on_video_tutorials):
            self._on_video_tutorials()

    def _render_step(self, step: TourStep) -> None:
        if callable(self._ensure_target_visible):
            self._ensure_target_visible(step.target_key)

        idx = self.controller.step_index
        total = self.controller.total_steps
        self.step_pill.set_text(f"Step {idx + 1} of {total}")

        for i, dot in enumerate(self._dots):
            dot.remove_css_class("guided-tour-dot-active")
            dot.remove_css_class("guided-tour-dot-done")
            if i == idx:
                dot.add_css_class("guided-tour-dot-active")
            elif i < idx:
                dot.add_css_class("guided-tour-dot-done")

        self.title_lbl.set_text(step.title)
        self.body_lbl.set_text(step.body)

        self.controller.evaluate_progress(self._current_snapshot())
        self._refresh_try_it_ui()

        show_links = self.controller.is_last_step and (
            callable(self._on_open_sample) or callable(self._on_video_tutorials)
        )
        self.links_row.set_visible(show_links)
        self.sample_btn.set_visible(callable(self._on_open_sample))
        self.video_btn.set_visible(callable(self._on_video_tutorials))

        self.back_btn.set_visible(not self.controller.is_first_step)
        self.next_btn.set_label("Start Drawing" if self.controller.is_last_step else "Next")
        self.skip_btn.set_visible(not self.controller.is_last_step)

        self.reposition()
        self._schedule_reposition()

    def _refresh_try_it_ui(self) -> None:
        step = self.controller.current_step
        if not step.try_it_prompt:
            self.try_box.set_visible(False)
            return

        self.try_box.set_visible(True)
        done = self.controller.is_current_goal_completed()
        self.try_box.remove_css_class("guided-tour-try-box")
        self.try_box.remove_css_class("guided-tour-try-done")
        self.try_lbl.remove_css_class("guided-tour-try-label")
        self.try_lbl.remove_css_class("guided-tour-done-label")

        if done:
            self.try_box.add_css_class("guided-tour-try-done")
            self.try_lbl.add_css_class("guided-tour-done-label")
            self.try_lbl.set_text(f"\u2713  {step.try_it_success}")
            self.helper_btn.set_visible(False)
        else:
            self.try_box.add_css_class("guided-tour-try-box")
            self.try_lbl.add_css_class("guided-tour-try-label")
            self.try_lbl.set_text(f"Try it: {step.try_it_prompt}")
            has_helper = bool(step.helper_action_label) and callable(self._on_helper_action)
            self.helper_btn.set_label(step.helper_action_label)
            self.helper_btn.set_visible(has_helper)

    def _resolve_target_rect(self, target_key: str) -> Rect | None:
        if not callable(self._resolve_target):
            return None
        widget = self._resolve_target(target_key)
        if widget is None or not widget.get_visible() or not widget.get_mapped():
            return None
        ok, bounds = widget.compute_bounds(self.overlay)
        if not ok:
            return None
        w = float(bounds.get_width())
        h = float(bounds.get_height())
        if w <= 1.0 or h <= 1.0:
            return None
        return Rect(float(bounds.get_x()), float(bounds.get_y()), w, h)

    def _schedule_reposition(self) -> None:
        if self._destroyed or not self.controller.active:
            return
        if self._reposition_idle_id is not None:
            return

        def _run() -> bool:
            self._reposition_idle_id = None
            if not self._destroyed and self.controller.active:
                self.reposition()
            return False

        self._reposition_idle_id = GLib.idle_add(_run)

    def reposition(self) -> None:
        """Recompute target bounds and move the floating callout card."""
        if self._destroyed or not self.controller.active:
            return
        win_w = float(self.overlay.get_width() or 1024)
        win_h = float(self.overlay.get_height() or 768)
        step = self.controller.current_step
        self._target_rect = self._resolve_target_rect(step.target_key)

        _min_w, nat_w, _mbw, _nbw = self.card.measure(Gtk.Orientation.HORIZONTAL, -1)
        card_w = float(max(_CARD_WIDTH, nat_w))
        _min_h, nat_h, _mbh, _nbh = self.card.measure(
            Gtk.Orientation.VERTICAL, int(card_w)
        )
        card_h = float(max(120, nat_h))

        placement = compute_callout_geometry(
            win_w,
            win_h,
            self._target_rect,
            card_w,
            card_h,
            step.preferred_side,
        )
        self._placement = placement
        self.card.set_margin_start(int(round(placement.card_x)))
        self.card.set_margin_top(int(round(placement.card_y)))
        self.highlight_area.queue_draw()

    def _draw_highlight(
        self,
        _area: Gtk.DrawingArea,
        cr: cairo.Context,
        _width: int,
        _height: int,
    ) -> None:
        """Draw only the soft target highlight ring and pointer arrow (no dim layer)."""
        if not self.controller.active:
            return
        cr.save()
        try:
            step = self.controller.current_step
            rect = self._target_rect
            if rect is not None and step.preferred_side != "center":
                pad = 4.0
                rx = rect.x - pad
                ry = rect.y - pad
                rw = rect.width + 2.0 * pad
                rh = rect.height + 2.0 * pad

                # Outer soft glow ring
                _rounded_rect_path(cr, rx - 2.0, ry - 2.0, rw + 4.0, rh + 4.0, 10.0)
                cr.set_source_rgba(0.294, 0.580, 1.0, 0.28)
                cr.set_line_width(6.0)
                cr.stroke()

                # Crisp inner highlight border
                _rounded_rect_path(cr, rx, ry, rw, rh, 8.0)
                cr.set_source_rgba(0.478, 0.702, 1.0, 0.95)
                cr.set_line_width(2.5)
                cr.stroke()

            self._draw_pointer_arrow(cr)
        finally:
            cr.restore()

    def _draw_pointer_arrow(self, cr: cairo.Context) -> None:
        pl = self._placement
        if pl.arrow_side == "none":
            return

        card_w = float(max(_CARD_WIDTH, self.card.get_width() or _CARD_WIDTH))
        card_h = float(max(80, self.card.get_height() or 160))
        x = pl.card_x
        y = pl.card_y
        off = pl.arrow_offset

        if pl.arrow_side == "top":
            pts = (
                (x + off - _ARROW_HALF_BASE, y + 1.0),
                (x + off + _ARROW_HALF_BASE, y + 1.0),
                (x + off, y - _ARROW_LEN),
            )
        elif pl.arrow_side == "bottom":
            pts = (
                (x + off - _ARROW_HALF_BASE, y + card_h - 1.0),
                (x + off + _ARROW_HALF_BASE, y + card_h - 1.0),
                (x + off, y + card_h + _ARROW_LEN),
            )
        elif pl.arrow_side == "left":
            pts = (
                (x + 1.0, y + off - _ARROW_HALF_BASE),
                (x + 1.0, y + off + _ARROW_HALF_BASE),
                (x - _ARROW_LEN, y + off),
            )
        else:
            pts = (
                (x + card_w - 1.0, y + off - _ARROW_HALF_BASE),
                (x + card_w - 1.0, y + off + _ARROW_HALF_BASE),
                (x + card_w + _ARROW_LEN, y + off),
            )

        cr.move_to(*pts[0])
        cr.line_to(*pts[2])
        cr.line_to(*pts[1])
        cr.close_path()
        cr.set_source_rgba(0.118, 0.141, 0.169, 1.0)
        cr.fill_preserve()
        cr.set_source_rgba(0.478, 0.702, 1.0, 0.72)
        cr.set_line_width(1.5)
        cr.stroke()
