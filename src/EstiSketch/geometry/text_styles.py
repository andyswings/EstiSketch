"""Headless text style presets and user-config persistence.

This module intentionally avoids ``gi``, ``Gtk``, ``cairo``, and ``bpy`` imports
so text style loading, caching, and application can be unit-tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import warnings

from ..config import get_config_dir

TEXT_STYLES_FILENAME = "text_styles.json"


@dataclass(frozen=True)
class TextStylePreset:
    """Reusable formatting preset for 2D plan ``Text`` annotations.

    Attributes:
        style_id: Stable slug identifier (e.g. ``"room_label"`` or ``"user_note"``).
        name: Human-readable preset name shown in UI pickers.
        font_family: Pango/Cairo font family name (e.g. ``"Sans"``).
        font_size: Font size in points (`float`).
        bold: Whether bold weight is enabled.
        italic: Whether italic slant is enabled.
        underline: Whether single underline is enabled.
        color: Normalized RGB color tuple with channels in ``[0.0, 1.0]``.
        builtin: ``True`` for shipped presets that cannot be deleted.
    """

    style_id: str
    name: str
    font_family: str = "Sans"
    font_size: float = 12.0
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: tuple[float, float, float] = (0.0, 0.0, 0.0)
    builtin: bool = False

    def to_dict(self) -> dict[str, object]:
        """Serialize this style preset to a JSON-compatible dict."""
        return {
            "style_id": self.style_id,
            "name": self.name,
            "font_family": self.font_family,
            "font_size": float(self.font_size),
            "bold": bool(self.bold),
            "italic": bool(self.italic),
            "underline": bool(self.underline),
            "color": [float(c) for c in self.color],
        }


BUILTIN_TEXT_STYLES: tuple[TextStylePreset, ...] = (
    TextStylePreset(
        style_id="room_label",
        name="Room Label",
        font_family="Sans",
        font_size=14.0,
        bold=True,
        color=(0.0, 0.0, 0.0),
        builtin=True,
    ),
    TextStylePreset(
        style_id="plan_note",
        name="Plan Note",
        font_family="Sans",
        font_size=11.0,
        color=(0.15, 0.15, 0.18),
        builtin=True,
    ),
    TextStylePreset(
        style_id="title_heading",
        name="Title Heading",
        font_family="Sans",
        font_size=20.0,
        bold=True,
        color=(0.0, 0.0, 0.0),
        builtin=True,
    ),
    TextStylePreset(
        style_id="detail_callout",
        name="Detail Callout",
        font_family="Monospace",
        font_size=10.0,
        color=(0.12, 0.22, 0.34),
        builtin=True,
    ),
    TextStylePreset(
        style_id="code_warning",
        name="Code / Caution",
        font_family="Sans",
        font_size=12.0,
        bold=True,
        italic=True,
        color=(0.75, 0.12, 0.12),
        builtin=True,
    ),
)

_CACHE_KEY: tuple[str, int] | None = None
_CACHE_USER_STYLES: tuple[TextStylePreset, ...] = ()


def _styles_path(config_dir: str | Path | None = None) -> Path:
    base = Path(config_dir) if config_dir is not None else Path(get_config_dir())
    return base / TEXT_STYLES_FILENAME


def _slugify_style_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return slug or "custom_style"


def _clamp_color(raw: object) -> tuple[float, float, float]:
    if isinstance(raw, (list, tuple)) and len(raw) >= 3:
        vals: list[float] = []
        for idx in range(3):
            try:
                vals.append(max(0.0, min(1.0, float(raw[idx]))))
            except (TypeError, ValueError):
                vals.append(0.0)
        return (vals[0], vals[1], vals[2])
    return (0.0, 0.0, 0.0)


def _read_user_styles(path: Path) -> tuple[TextStylePreset, ...]:
    """Read user-defined styles with mtime-keyed in-process caching."""
    global _CACHE_KEY, _CACHE_USER_STYLES
    if not path.is_file():
        return ()
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return ()
    key = (str(path.resolve()), mtime_ns)
    if _CACHE_KEY == key:
        return _CACHE_USER_STYLES

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        warnings.warn(
            f"Failed to load user text styles from '{path}': {exc}",
            UserWarning,
            stacklevel=2,
        )
        return ()

    entries = raw.get("styles", []) if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return ()

    builtin_ids = {p.style_id for p in BUILTIN_TEXT_STYLES}
    loaded: list[TextStylePreset] = []
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        style_id = str(item.get("style_id") or "").strip() or _slugify_style_id(name)
        if style_id in builtin_ids:
            style_id = f"user_{style_id}"
        if style_id in seen:
            continue
        seen.add(style_id)
        try:
            font_size = max(6.0, min(72.0, float(item.get("font_size", 12.0))))
        except (TypeError, ValueError):
            font_size = 12.0
        loaded.append(
            TextStylePreset(
                style_id=style_id,
                name=name,
                font_family=str(item.get("font_family") or "Sans"),
                font_size=font_size,
                bold=bool(item.get("bold", False)),
                italic=bool(item.get("italic", False)),
                underline=bool(item.get("underline", False)),
                color=_clamp_color(item.get("color")),
                builtin=False,
            )
        )

    result = tuple(loaded)
    _CACHE_KEY = key
    _CACHE_USER_STYLES = result
    return result


def _write_user_styles(path: Path, styles: list[TextStylePreset]) -> None:
    global _CACHE_KEY, _CACHE_USER_STYLES
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": 1, "styles": [s.to_dict() for s in styles]}
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    _CACHE_KEY = (str(path.resolve()), path.stat().st_mtime_ns)
    _CACHE_USER_STYLES = tuple(styles)


def load_text_styles(config_dir: str | Path | None = None) -> list[TextStylePreset]:
    """Return built-in text styles followed by persisted user text styles."""
    return [*BUILTIN_TEXT_STYLES, *_read_user_styles(_styles_path(config_dir))]


def get_text_style(
    style_id: str,
    config_dir: str | Path | None = None,
) -> TextStylePreset | None:
    """Look up a built-in or user-saved text style preset by ``style_id``."""
    target = style_id.strip()
    if not target:
        return None
    for preset in load_text_styles(config_dir):
        if preset.style_id == target:
            return preset
    return None


def make_user_text_style_id(name: str) -> str:
    """Generate a non-conflicting ``style_id`` slug for a user-saved preset name."""
    base = _slugify_style_id(name)
    builtin_ids = {p.style_id for p in BUILTIN_TEXT_STYLES}
    return f"user_{base}" if base in builtin_ids else base


def save_user_text_style(
    preset: TextStylePreset,
    config_dir: str | Path | None = None,
) -> TextStylePreset:
    """Persist or update a user text style preset in ``text_styles.json``.

    Args:
        preset: Preset definition to store. Built-in IDs are prefixed with ``user_``
            so shipped defaults are never overwritten.
        config_dir: Optional override directory (used by unit tests).

    Returns:
        Normalized saved :class:`TextStylePreset` with ``builtin=False``.
    """
    name = preset.name.strip()
    if not name:
        raise ValueError("Text style name cannot be empty")
    builtin_ids = {p.style_id for p in BUILTIN_TEXT_STYLES}
    style_id = preset.style_id.strip() or make_user_text_style_id(name)
    if style_id in builtin_ids:
        style_id = f"user_{style_id}"

    saved = TextStylePreset(
        style_id=style_id,
        name=name,
        font_family=preset.font_family or "Sans",
        font_size=max(6.0, min(72.0, float(preset.font_size))),
        bold=bool(preset.bold),
        italic=bool(preset.italic),
        underline=bool(preset.underline),
        color=_clamp_color(preset.color),
        builtin=False,
    )
    path = _styles_path(config_dir)
    existing = list(_read_user_styles(path))
    updated = [s for s in existing if s.style_id != saved.style_id]
    updated.append(saved)
    _write_user_styles(path, updated)
    return saved


def delete_user_text_style(
    style_id: str,
    config_dir: str | Path | None = None,
) -> bool:
    """Remove a user-saved text style preset by ``style_id``.

    Returns:
        ``True`` if a matching user preset was removed, ``False`` otherwise.
    """
    target = style_id.strip()
    if not target:
        return False
    path = _styles_path(config_dir)
    existing = list(_read_user_styles(path))
    remaining = [s for s in existing if s.style_id != target]
    if len(remaining) == len(existing):
        return False
    _write_user_styles(path, remaining)
    return True


def apply_text_style(text_obj: object, preset: TextStylePreset) -> None:
    """Apply all formatting properties from ``preset`` onto a ``Text`` instance."""
    setattr(text_obj, "style_id", preset.style_id)
    setattr(text_obj, "font_family", preset.font_family)
    setattr(text_obj, "font_size", float(preset.font_size))
    setattr(text_obj, "bold", bool(preset.bold))
    setattr(text_obj, "italic", bool(preset.italic))
    setattr(text_obj, "underline", bool(preset.underline))
    setattr(text_obj, "color", (float(preset.color[0]), float(preset.color[1]), float(preset.color[2])))
