"""Headless first-run Guided Tour model, state controller, and callout geometry.

This module is strictly free of ``gi``, ``Gtk``, and ``cairo`` imports so it can
be unit-tested headlessly under standard ``pytest``. All layout coordinates are
in logical screen pixels.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

PreferredSide = Literal["bottom", "top", "left", "right", "center"]
ArrowSide = Literal["top", "bottom", "left", "right", "none"]

_AUTO_START_OUTCOMES = frozenset({"closed", "new_plan", "sample", "no_welcome"})


@dataclass(frozen=True)
class TourStep:
    """Definition of a single step in the beginner Guided Tour."""

    step_id: str
    title: str
    body: str
    target_key: str
    preferred_side: PreferredSide
    try_it_prompt: str = ""
    try_it_success: str = ""
    try_it_goal: str = ""
    helper_action_label: str = ""
    helper_action_id: str = ""


GUIDED_TOUR_STEPS: tuple[TourStep, ...] = (
    TourStep(
        step_id="welcome_canvas",
        title="Welcome to Your Drawing Board",
        body=(
            "This open grid is where you sketch your floor plan — just like graph paper, "
            "except EstiSketch keeps every measurement accurate for you.\n\n"
            "Scroll your mouse wheel to zoom in and out, and hold the middle or right "
            "mouse button (or pick the hand icon in the toolbar) to slide the view around."
        ),
        target_key="canvas",
        preferred_side="center",
    ),
    TourStep(
        step_id="draw_walls",
        title="Draw Your First Wall",
        body=(
            "Walls are the easiest place to start. Click once to begin a wall, move your "
            "mouse to where you want it to end, and click again to place it. Keep clicking "
            "to connect corners around a room."
        ),
        target_key="draw_walls",
        preferred_side="bottom",
        try_it_prompt=(
            "Click the highlighted Wall icon, click a start point on the canvas, "
            "move your mouse, and click again. Press Esc or double-click when finished."
        ),
        try_it_success="Nice! You drew your first wall.",
        try_it_goal="wall_drawn",
        helper_action_label="Activate Wall Tool",
        helper_action_id="tool:draw_walls",
    ),
    TourStep(
        step_id="draw_rooms",
        title="Create a Room",
        body=(
            "Rooms give your plan labeled floor areas, materials, and automatic square "
            "footage. Click each corner of a space in order to trace its shape."
        ),
        target_key="draw_rooms",
        preferred_side="bottom",
        try_it_prompt=(
            "Click the Room tool, then click each corner of a space and click the "
            "starting corner (or press Esc) to close it."
        ),
        try_it_success="Great! Your room is ready with automatic area calculations.",
        try_it_goal="room_drawn",
        helper_action_label="Activate Room Tool",
        helper_action_id="tool:draw_rooms",
    ),
    TourStep(
        step_id="doors_windows",
        title="Place Doors & Windows",
        body=(
            "Adding doors and windows automatically cuts the opening right out of the wall "
            "for you — no manual erasing needed. Pick the Door or Window tool and hover "
            "over any wall to preview where it lands."
        ),
        target_key="add_doors",
        preferred_side="bottom",
        try_it_prompt=(
            "Pick the Door or Window tool and click directly on any wall to drop it into place."
        ),
        try_it_success="Awesome! Opening placed right into your wall.",
        try_it_goal="opening_placed",
        helper_action_label="Activate Door Tool",
        helper_action_id="tool:add_doors",
    ),
    TourStep(
        step_id="more_tools",
        title="More Building Tools (Cabinets, Stairs & Roofs)",
        body=(
            "To keep the toolbar tidy, related tools are tucked under the small downward "
            "arrows (\u25be). Click any arrow to find cabinets, appliances, electrical "
            "outlets, stairs, roofs, structural beams, and measurement labels."
        ),
        target_key="flyout_interior",
        preferred_side="bottom",
    ),
    TourStep(
        step_id="properties_layers",
        title="Customize Anything in Properties & Layers",
        body=(
            "Want to rename a room, change a door size, adjust wall thickness, or switch "
            "flooring? Select anything on your plan and its options show up right here. "
            "You can also organize drawings into layers."
        ),
        target_key="properties_dock",
        preferred_side="left",
        try_it_prompt=(
            "Use the Select arrow to click any wall, room, or door on the canvas to "
            "inspect and adjust its size, name, or finish here."
        ),
        try_it_success="Got it! You can customize anything you select right here.",
        try_it_goal="item_selected",
        helper_action_label="Activate Select Tool",
        helper_action_id="tool:pointer",
    ),
    TourStep(
        step_id="preview_3d",
        title="See Your Plan in 3D",
        body=(
            "You don't have to imagine how your floor plan looks in real life. Switch to "
            "3D or Split view at the top center anytime to walk around your rooms, walls, "
            "doors, and windows live."
        ),
        target_key="view_mode_3d",
        preferred_side="bottom",
        try_it_prompt=(
            "Click 3D or Split at the top center to see your floor plan come to life in 3D."
        ),
        try_it_success="Looking good! Drag in the 3D view to orbit around your plan.",
        try_it_goal="view_3d_entered",
        helper_action_label="Switch to 3D View",
        helper_action_id="view:3d",
    ),
    TourStep(
        step_id="save_units_help",
        title="Save, Units & Where to Get Help",
        body=(
            "A few handy safety nets as you get started:\n"
            "\u2022 Save your work anytime with the Save icon or Ctrl+S.\n"
            "\u2022 Made a mistake? Undo is right next to it (Ctrl+Z).\n"
            "\u2022 Switch between feet/inches and metric in the bottom-right corner.\n"
            "\u2022 Restart this tour anytime from Help \u2192 Guided Tour or Ctrl+K."
        ),
        target_key="save_and_help",
        preferred_side="bottom",
    ),
)


@dataclass(frozen=True)
class TourSnapshot:
    """Lightweight count snapshot of workspace objects used for 'Try it' checks."""

    wall_count: int = 0
    room_count: int = 0
    door_count: int = 0
    window_count: int = 0
    selected_count: int = 0
    view_mode: str = "2d"


def snapshot_from_workspace(canvas: object, view_mode: str = "2d") -> TourSnapshot:
    """Capture counts from a canvas object and active view mode defensively."""
    wall_sets = getattr(canvas, "wall_sets", None) or ()
    wall_count = sum(len(ws) for ws in wall_sets if ws is not None)
    rooms = getattr(canvas, "rooms", None) or ()
    doors = getattr(canvas, "doors", None) or ()
    windows = getattr(canvas, "windows", None) or ()
    selected = getattr(canvas, "selected_items", None) or ()
    return TourSnapshot(
        wall_count=wall_count,
        room_count=len(rooms),
        door_count=len(doors),
        window_count=len(windows),
        selected_count=len(selected),
        view_mode=str(view_mode or "2d").lower(),
    )


def should_auto_start_tour(show_on_startup: bool, welcome_outcome: str) -> bool:
    """Return True when the first-run Guided Tour should auto-start after startup."""
    if not show_on_startup:
        return False
    return str(welcome_outcome or "").strip().lower() in _AUTO_START_OUTCOMES


@dataclass
class GuidedTourController:
    """Headless state machine for stepping through ``GUIDED_TOUR_STEPS``."""

    steps: tuple[TourStep, ...] = GUIDED_TOUR_STEPS
    active: bool = False
    step_index: int = 0
    completed_goals: set[str] = field(default_factory=set)
    _step_baseline: TourSnapshot = field(default_factory=TourSnapshot)

    @property
    def total_steps(self) -> int:
        """Total number of steps in the tour."""
        return len(self.steps)

    @property
    def current_step(self) -> TourStep:
        """Return the currently active ``TourStep``."""
        clamped = max(0, min(self.step_index, len(self.steps) - 1))
        return self.steps[clamped]

    @property
    def is_first_step(self) -> bool:
        """Whether the tour is currently on the first step."""
        return self.step_index <= 0

    @property
    def is_last_step(self) -> bool:
        """Whether the tour is currently on the final step."""
        return self.step_index >= len(self.steps) - 1

    def start(self, snapshot: TourSnapshot | None = None) -> TourStep:
        """Start fresh from Step 1 and reset completed 'Try it' goals."""
        self.active = True
        self.step_index = 0
        self.completed_goals.clear()
        self._step_baseline = snapshot if snapshot is not None else TourSnapshot()
        return self.current_step

    def next_step(self, snapshot: TourSnapshot | None = None) -> TourStep | None:
        """Advance to the next step, or return ``None`` if already on the final step."""
        if not self.active or self.is_last_step:
            return None
        self.step_index += 1
        self._step_baseline = snapshot if snapshot is not None else TourSnapshot()
        return self.current_step

    def prev_step(self, snapshot: TourSnapshot | None = None) -> TourStep:
        """Move back one step (clamped to Step 1) and refresh baseline snapshot."""
        self.step_index = max(0, self.step_index - 1)
        self._step_baseline = snapshot if snapshot is not None else TourSnapshot()
        return self.current_step

    def is_current_goal_completed(self) -> bool:
        """Return True if the active step's 'Try it' goal has been completed."""
        goal = self.current_step.try_it_goal
        return bool(goal) and goal in self.completed_goals

    def evaluate_progress(self, snapshot: TourSnapshot) -> bool:
        """Check whether ``snapshot`` completes the active step's 'Try it' goal.

        Returns True when the goal is complete (newly or previously).
        """
        if not self.active:
            return False
        goal = self.current_step.try_it_goal
        if not goal:
            return False
        if goal in self.completed_goals:
            return True

        base = self._step_baseline
        achieved = False
        if goal == "wall_drawn":
            achieved = snapshot.wall_count > base.wall_count
        elif goal == "room_drawn":
            achieved = snapshot.room_count > base.room_count
        elif goal == "opening_placed":
            achieved = (snapshot.door_count + snapshot.window_count) > (
                base.door_count + base.window_count
            )
        elif goal == "item_selected":
            achieved = snapshot.selected_count > 0
        elif goal == "view_3d_entered":
            achieved = snapshot.view_mode in ("3d", "split")

        if achieved:
            self.completed_goals.add(goal)
        return achieved

    def skip(self) -> bool:
        """Deactivate the tour after skipping and signal startup opt-out."""
        self.active = False
        return True

    def finish(self) -> bool:
        """Deactivate the tour on completion and signal startup opt-out."""
        self.active = False
        return True


@dataclass(frozen=True)
class Rect:
    """Axis-aligned rectangle in logical screen pixels."""

    x: float
    y: float
    width: float
    height: float

    @property
    def center_x(self) -> float:
        return self.x + self.width * 0.5

    @property
    def center_y(self) -> float:
        return self.y + self.height * 0.5

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height


@dataclass(frozen=True)
class CalloutPlacement:
    """Computed top-left card position and pointer arrow side in logical pixels."""

    card_x: float
    card_y: float
    arrow_side: ArrowSide
    arrow_offset: float


def _opposite_side(side: str) -> ArrowSide:
    if side == "top":
        return "bottom"
    if side == "bottom":
        return "top"
    if side == "left":
        return "right"
    if side == "right":
        return "left"
    return "none"


def _clamp(value: float, low: float, high: float) -> float:
    if high < low:
        return low
    return max(low, min(high, value))


def compute_callout_geometry(
    window_w: float,
    window_h: float,
    target_rect: Rect | None,
    card_w: float,
    card_h: float,
    preferred_side: str,
    *,
    margin: float = 12.0,
    gap: float = 14.0,
) -> CalloutPlacement:
    """Position the floating callout card adjacent to ``target_rect`` inside the window.

    When ``target_rect`` is ``None`` or ``preferred_side == "center"``, centers the
    card cleanly (using ``target_rect`` when large like the 2D canvas) with no arrow.
    Otherwise tries ``preferred_side``, flips to the opposite side if it overflows,
    falls back to the remaining sides, and clamps coordinates inside ``margin``.
    """
    win_w = max(card_w + 2.0 * margin, float(window_w))
    win_h = max(card_h + 2.0 * margin, float(window_h))
    max_x = max(margin, win_w - card_w - margin)
    max_y = max(margin, win_h - card_h - margin)

    if target_rect is None or preferred_side == "center":
        if target_rect is not None and target_rect.width >= card_w * 0.8:
            cx = target_rect.center_x - card_w * 0.5
            cy = target_rect.y + max(margin * 2.0, (target_rect.height - card_h) * 0.36)
        else:
            cx = (win_w - card_w) * 0.5
            cy = (win_h - card_h) * 0.42
        return CalloutPlacement(
            card_x=_clamp(cx, margin, max_x),
            card_y=_clamp(cy, margin, max_y),
            arrow_side="none",
            arrow_offset=0.0,
        )

    candidates: list[str] = [preferred_side]
    opp = _opposite_side(preferred_side)
    if opp != "none" and opp not in candidates:
        candidates.append(opp)
    for side in ("bottom", "top", "left", "right"):
        if side not in candidates:
            candidates.append(side)

    def _raw_pos(side: str) -> tuple[float, float]:
        if side == "bottom":
            return (target_rect.center_x - card_w * 0.5, target_rect.bottom + gap)
        if side == "top":
            return (target_rect.center_x - card_w * 0.5, target_rect.y - gap - card_h)
        if side == "left":
            return (target_rect.x - gap - card_w, target_rect.center_y - card_h * 0.5)
        return (target_rect.right + gap, target_rect.center_y - card_h * 0.5)

    def _fits(side: str, rx: float, ry: float) -> bool:
        if side == "bottom":
            return ry + card_h <= win_h - margin
        if side == "top":
            return ry >= margin
        if side == "left":
            return rx >= margin
        return rx + card_w <= win_w - margin

    chosen_side: str = preferred_side if preferred_side in ("top", "bottom", "left", "right") else "bottom"
    raw_x, raw_y = _raw_pos(chosen_side)
    for side in candidates:
        rx, ry = _raw_pos(side)
        if _fits(side, rx, ry):
            chosen_side = side
            raw_x, raw_y = rx, ry
            break

    card_x = _clamp(raw_x, margin, max_x)
    card_y = _clamp(raw_y, margin, max_y)
    arrow_side = _opposite_side(chosen_side)

    if arrow_side in ("top", "bottom"):
        edge_len = max(40.0, card_w)
        offset = _clamp(target_rect.center_x - card_x, 20.0, edge_len - 20.0)
    else:
        edge_len = max(40.0, card_h)
        offset = _clamp(target_rect.center_y - card_y, 20.0, edge_len - 20.0)

    return CalloutPlacement(
        card_x=card_x,
        card_y=card_y,
        arrow_side=arrow_side,
        arrow_offset=offset,
    )
