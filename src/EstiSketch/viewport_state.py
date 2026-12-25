"""Headless 2D canvas viewport (zoom and pan) persistence helpers.

Stores per-project zoom level and pan offset in the user's writable EstiSketch
configuration directory so pan/zoom survives closing without saving, while
keeping project XML/.esk files self-contained and leaving new projects at the
configured default zoom and ruler offset.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import tempfile
import time
import warnings

from . import config
from .Canvas.utils import MAX_CANVAS_ZOOM, MIN_CANVAS_ZOOM

VIEWPORT_STATE_FILENAME = "viewport_state.json"
MAX_STORED_VIEWPORTS = 100
DEFAULT_RULER_OFFSET = 80.0
_MTIME_TOLERANCE_SEC = 0.5


@dataclass(frozen=True)
class CanvasViewport:
    """Validated 2D canvas viewport state.

    Attributes:
        zoom: Dimensionless zoom multiplier clamped to ``[MIN_CANVAS_ZOOM, MAX_CANVAS_ZOOM]``.
        offset_x: Horizontal pan offset in screen pixels.
        offset_y: Vertical pan offset in screen pixels.
    """

    zoom: float
    offset_x: float
    offset_y: float


def _finite_number(val: object) -> float | None:
    """Return ``float(val)`` when ``val`` is a finite real number (excluding booleans)."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    fval = float(val)
    if not math.isfinite(fval):
        return None
    return fval


def normalize_viewport(
    zoom: object,
    offset_x: object,
    offset_y: object,
) -> CanvasViewport | None:
    """Validate and clamp a 2D viewport triple, returning ``None`` if invalid.

    Args:
        zoom: Candidate dimensionless zoom multiplier (must be finite and ``> 0``).
        offset_x: Candidate horizontal pan offset in screen pixels.
        offset_y: Candidate vertical pan offset in screen pixels.

    Returns:
        A clamped ``CanvasViewport`` or ``None`` if any value is invalid.
    """
    z = _finite_number(zoom)
    ox = _finite_number(offset_x)
    oy = _finite_number(offset_y)
    if z is None or ox is None or oy is None or z <= 0.0:
        return None
    clamped_zoom = max(MIN_CANVAS_ZOOM, min(MAX_CANVAS_ZOOM, z))
    return CanvasViewport(zoom=clamped_zoom, offset_x=ox, offset_y=oy)


def default_canvas_viewport(canvas: object) -> CanvasViewport:
    """Compute the default viewport for a new or legacy project on ``canvas``.

    Reads ``DEFAULT_ZOOM_LEVEL`` from ``canvas.config`` (fallback ``1.0``) and
    ``ruler_offset`` from ``canvas`` (fallback ``DEFAULT_RULER_OFFSET`` px).
    """
    cfg = getattr(canvas, "config", None)
    raw_zoom = getattr(cfg, "DEFAULT_ZOOM_LEVEL", 1.0) if cfg is not None else 1.0
    z = _finite_number(raw_zoom)
    if z is None or z <= 0.0:
        z = 1.0
    clamped_zoom = max(MIN_CANVAS_ZOOM, min(MAX_CANVAS_ZOOM, z))

    raw_ruler = getattr(canvas, "ruler_offset", DEFAULT_RULER_OFFSET)
    ruler = _finite_number(raw_ruler)
    if ruler is None:
        ruler = DEFAULT_RULER_OFFSET
    return CanvasViewport(zoom=clamped_zoom, offset_x=ruler, offset_y=ruler)


def read_canvas_viewport(canvas: object) -> CanvasViewport | None:
    """Read and validate ``canvas.zoom``, ``offset_x``, and ``offset_y``."""
    return normalize_viewport(
        getattr(canvas, "zoom", None),
        getattr(canvas, "offset_x", None),
        getattr(canvas, "offset_y", None),
    )


def apply_canvas_viewport(canvas: object, viewport: CanvasViewport) -> None:
    """Apply ``viewport`` coordinates directly to ``canvas``."""
    setattr(canvas, "zoom", viewport.zoom)
    setattr(canvas, "offset_x", viewport.offset_x)
    setattr(canvas, "offset_y", viewport.offset_y)


def reset_canvas_viewport(canvas: object) -> CanvasViewport:
    """Reset ``canvas`` to its default zoom and ruler-offset pan position."""
    vp = default_canvas_viewport(canvas)
    apply_canvas_viewport(canvas, vp)
    return vp


def get_viewport_state_path(config_dir: str | Path | None = None) -> Path:
    """Return the writable per-user JSON path for cached project viewports."""
    base = Path(config_dir) if config_dir is not None else Path(config.get_config_dir())
    return base / VIEWPORT_STATE_FILENAME


def _normalize_project_key(filepath: str | Path) -> str:
    """Return a normalized absolute path key suitable for cross-platform lookup."""
    return os.path.normcase(os.path.abspath(str(filepath)))


def _load_all_viewports(path: Path) -> dict[str, dict[str, float]]:
    """Load the viewport cache mapping from ``path``, returning ``{}`` if missing or invalid."""
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("Viewport state root must be a JSON object")
    except (OSError, json.JSONDecodeError, ValueError, TypeError) as exc:
        warnings.warn(
            f"Could not read viewport state from '{path}': {exc}",
            UserWarning,
            stacklevel=2,
        )
        return {}

    cleaned: dict[str, dict[str, float]] = {}
    for key, entry in raw.items():
        if not isinstance(key, str) or not isinstance(entry, dict):
            continue
        vp = normalize_viewport(
            entry.get("zoom"),
            entry.get("offset_x"),
            entry.get("offset_y"),
        )
        saved_at = _finite_number(entry.get("saved_at"))
        if vp is None or saved_at is None:
            continue
        cleaned[key] = {
            "zoom": vp.zoom,
            "offset_x": vp.offset_x,
            "offset_y": vp.offset_y,
            "saved_at": saved_at,
        }
    return cleaned


def load_project_viewport(
    filepath: str | Path,
    *,
    config_dir: str | Path | None = None,
) -> tuple[CanvasViewport, float] | None:
    """Load the cached ``(viewport, saved_at_epoch_sec)`` for ``filepath``, if present."""
    path = get_viewport_state_path(config_dir)
    entries = _load_all_viewports(path)
    entry = entries.get(_normalize_project_key(filepath))
    if entry is None:
        return None
    vp = normalize_viewport(entry["zoom"], entry["offset_x"], entry["offset_y"])
    if vp is None:
        return None
    return (vp, entry["saved_at"])


def save_project_viewport(
    filepath: str | Path,
    viewport: CanvasViewport,
    *,
    config_dir: str | Path | None = None,
    saved_at: float | None = None,
) -> Path:
    """Atomically store ``viewport`` for ``filepath``, pruning oldest entries beyond cap.

    Args:
        filepath: Project file path (normalized via ``os.path.normcase(os.path.abspath(...))``).
        viewport: Validated 2D canvas viewport to persist.
        config_dir: Optional config directory override (defaults to user config dir).
        saved_at: Optional Unix epoch timestamp override (defaults to ``time.time()``).

    Returns:
        Path to the written viewport cache JSON file.
    """
    path = get_viewport_state_path(config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = _load_all_viewports(path)
    ts = float(saved_at) if saved_at is not None else time.time()
    entries[_normalize_project_key(filepath)] = {
        "zoom": float(viewport.zoom),
        "offset_x": float(viewport.offset_x),
        "offset_y": float(viewport.offset_y),
        "saved_at": ts,
    }

    if len(entries) > MAX_STORED_VIEWPORTS:
        ordered = sorted(entries.items(), key=lambda kv: kv[1]["saved_at"], reverse=True)
        entries = dict(ordered[:MAX_STORED_VIEWPORTS])

    fd, tmp_name = tempfile.mkstemp(
        prefix=".viewport_state_",
        suffix=".tmp",
        dir=str(path.parent),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(entries, fh, indent=2, sort_keys=True)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def resolve_project_viewport_on_open(
    filepath: str | Path,
    *,
    xml_viewport: CanvasViewport | None,
    config_dir: str | Path | None = None,
) -> CanvasViewport | None:
    """Choose the viewport to apply when opening ``filepath``.

    Precedence:
    1. If no local cache exists, use ``xml_viewport``.
    2. If the project has no ``xml_viewport`` (legacy file), use the local cache.
    3. If the local cache is at least as new as the file's mtime (within tolerance),
       prefer the local cache so exit-without-saving pan/zoom is restored.
    4. Otherwise, prefer ``xml_viewport`` because the file was updated externally.
    """
    local = load_project_viewport(filepath, config_dir=config_dir)
    if local is None:
        return xml_viewport
    local_vp, saved_at = local
    if xml_viewport is None:
        return local_vp
    try:
        file_mtime = os.path.getmtime(filepath)
    except OSError:
        return local_vp
    if saved_at >= file_mtime - _MTIME_TOLERANCE_SEC:
        return local_vp
    return xml_viewport
