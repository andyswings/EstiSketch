"""Headless state machine and math helpers for modeless inline measurement input.

All coordinates and lengths are in **inches** (2D Y-down model space). This module
intentionally avoids ``gi``, ``Gtk``, ``cairo``, and ``bpy`` imports so it can be
unit-tested headlessly under standard ``pytest``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Literal

from ..measurement_utils import MeasurementConverter

Point2D = tuple[float, float]
InlineKeyAction = Literal["ignored", "updated", "commit", "cleared"]

_MAX_BUFFER_LEN: int = 24
_ACTIVE_EXTRA_CHARS: frozenset[str] = frozenset(
    {"'", '"', "/", "-", " ", "f", "t", "i", "n", "m", "c"}
)


@dataclass
class InlineMeasurementState:
    """Mutable buffer holding a user's in-progress modeless length entry."""

    buffer: str = ""
    error: str = ""

    @property
    def active(self) -> bool:
        """Return True when the user has started typing a length."""
        return bool(self.buffer)

    def clear(self) -> None:
        """Reset both the typed buffer and any validation error message."""
        self.buffer = ""
        self.error = ""

    def feed_key(self, keyname: str, unicode_char: str = "") -> InlineKeyAction:
        """Process one key press during an active drawing segment.

        When the buffer is empty, only digits (``0``–``9``) and ``.`` are accepted so
        single-letter tool shortcuts (``R``, ``F``, ``W``, ``L``, ``M``, ``V``, ``T``)
        continue working untouched. Once active, unit letters, quotes, slashes, spaces,
        and ``-`` are also captured.

        Args:
            keyname: Lowercase GTK key name (e.g. ``"return"``, ``"escape"``, ``"backspace"``).
            unicode_char: Printable character produced by the key event, if any.

        Returns:
            One of ``"ignored"``, ``"updated"``, ``"commit"``, or ``"cleared"``.
        """
        key = str(keyname or "").strip().lower()
        if key in ("return", "kp_enter"):
            if self.buffer.strip():
                return "commit"
            return "ignored"
        if key == "escape":
            if self.buffer or self.error:
                self.clear()
                return "cleared"
            return "ignored"
        if key == "backspace":
            if self.buffer:
                self.buffer = self.buffer[:-1]
                self.error = ""
                return "updated"
            return "ignored"

        ch = str(unicode_char or "")
        if len(ch) != 1 or ord(ch) < 32:
            return "ignored"

        if not self.buffer:
            if ch.isdigit() or ch == ".":
                self.buffer = ch
                self.error = ""
                return "updated"
            return "ignored"

        if len(self.buffer) >= _MAX_BUFFER_LEN:
            return "ignored"
        if ch.isdigit() or ch == "." or ch.lower() in _ACTIVE_EXTRA_CHARS:
            self.buffer += ch
            self.error = ""
            return "updated"
        return "ignored"


def parse_inline_length_inches(text: str) -> float | None:
    """Parse an imperial or metric inline length string into positive **inches**.

    Args:
        text: User-entered measurement string (e.g. ``"12' 6\""``, ``"144"``, ``"3.5m"``).

    Returns:
        Positive finite length in inches, or ``None`` if invalid or non-positive.
    """
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        value = float(MeasurementConverter.parse_measurement(raw))
    except (ValueError, TypeError):
        return None
    if not math.isfinite(value) or value <= 0.0:
        return None
    return value


def compute_segment_endpoint(
    start: Point2D,
    direction_ref: Point2D,
    length_in: float,
    fallback_angle_rad: float = 0.0,
) -> Point2D:
    """Compute an endpoint at ``length_in`` inches from ``start`` along ``direction_ref``.

    Args:
        start: Segment start point ``(x, y)`` in inches.
        direction_ref: Preview/cursor point indicating direction from ``start``.
        length_in: Desired positive segment length in inches.
        fallback_angle_rad: Angle in radians used when ``direction_ref == start``.

    Returns:
        Computed endpoint ``(x, y)`` in inches.
    """
    dx = float(direction_ref[0]) - float(start[0])
    dy = float(direction_ref[1]) - float(start[1])
    dist = math.hypot(dx, dy)
    if dist <= 1e-6:
        ux = math.cos(fallback_angle_rad)
        uy = math.sin(fallback_angle_rad)
    else:
        ux = dx / dist
        uy = dy / dist
    length = float(length_in)
    return (float(start[0]) + length * ux, float(start[1]) + length * uy)
