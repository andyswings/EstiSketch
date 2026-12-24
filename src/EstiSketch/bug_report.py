"""Headless diagnostics collection and bug report ZIP bundle builder.

This module inspects EstiSketch application/canvas state without importing
``gi``, ``Gtk``, or ``cairo`` so it can be unit-tested headlessly and reused
from CLI or GUI bug-reporting workflows.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import tempfile
from typing import Any, TypedDict
from urllib.parse import urlencode
import zipfile

from . import esk_archive, native_3d
from .version import __version__

GITHUB_ISSUES_URL = "https://github.com/andyswings/EstiSketch/issues/new"
DEFAULT_BUNDLE_PREFIX = "estisketch_bug_report"

_SANITIZED_SETTINGS_KEYS: tuple[str, ...] = (
    "DEFAULT_UNITS",
    "DEFAULT_FILE_FORMAT",
    "PIXELS_PER_INCH",
    "SNAP_ENABLED",
    "SNAP_TO_ANGLE_INCREMENT",
    "SHOW_GRID",
    "SHOW_RULERS",
    "SHOW_ROOM_TAGS",
    "SHOW_MEASUREMENT_HINTS",
    "AUTOSAVE_ENABLED",
    "AUTOSAVE_INTERVAL_MINUTES",
    "ENABLE_UNDO_REDO_LIMIT",
    "UNDO_REDO_MAX",
)


@dataclass
class BugReportInput:
    """User-entered bug report metadata and attachment preferences.

    Attributes:
        title: Concise summary of the issue.
        description: Detailed explanation of observed vs. expected behavior.
        steps_to_reproduce: Ordered steps or notes to reproduce the issue.
        include_screenshot: Whether to embed ``screenshot.png`` in the ZIP bundle.
        include_project: Whether to embed ``project.esk`` in the ZIP bundle.
        crash_log: Optional scrubbed traceback or fault log text.
    """

    title: str
    description: str
    steps_to_reproduce: str = ""
    include_screenshot: bool = True
    include_project: bool = False
    crash_log: str = ""


def _flatten_wall_sets(canvas: object) -> list[object]:
    walls: list[object] = []
    for wall_set in getattr(canvas, "wall_sets", []) or []:
        walls.extend(list(wall_set or []))
    return walls


def _flatten_polyline_sets(canvas: object) -> list[object]:
    polylines: list[object] = []
    for pset in getattr(canvas, "polyline_sets", []) or []:
        polylines.extend(list(pset or []))
    return polylines


def _unwrap_opening_entry(item: object) -> object:
    """Extract the Door or Window object from a ``(wall, opening, ratio)`` tuple."""
    if isinstance(item, tuple) and len(item) >= 2:
        return item[1]
    return item


def _iter_layer_objects(canvas: object) -> list[object]:
    """Return a flat list of all canvas objects carrying layer/level metadata."""
    objs: list[object] = []
    objs.extend(_flatten_wall_sets(canvas))
    objs.extend(list(getattr(canvas, "polylines", []) or []))
    objs.extend(_flatten_polyline_sets(canvas))
    for attr in ("doors", "windows"):
        for entry in list(getattr(canvas, attr, []) or []):
            objs.append(_unwrap_opening_entry(entry))
    for attr in (
        "rooms",
        "floor_openings",
        "fixtures",
        "columns",
        "beams",
        "railings",
        "stairs",
        "roofs",
        "circles",
        "arcs",
        "dimensions",
        "dimension_chains",
        "texts",
        "blueprints",
        "groups",
        "custom_assets",
    ):
        objs.extend(list(getattr(canvas, attr, []) or []))
    return objs


def _collect_object_counts(canvas: object) -> dict[str, int]:
    wall_sets = list(getattr(canvas, "wall_sets", []) or [])
    walls = _flatten_wall_sets(canvas)
    polyline_sets = list(getattr(canvas, "polyline_sets", []) or [])
    return {
        "wall_sets": len(wall_sets),
        "walls": len(walls),
        "rooms": len(list(getattr(canvas, "rooms", []) or [])),
        "floor_openings": len(list(getattr(canvas, "floor_openings", []) or [])),
        "doors": len(list(getattr(canvas, "doors", []) or [])),
        "windows": len(list(getattr(canvas, "windows", []) or [])),
        "fixtures": len(list(getattr(canvas, "fixtures", []) or [])),
        "columns": len(list(getattr(canvas, "columns", []) or [])),
        "beams": len(list(getattr(canvas, "beams", []) or [])),
        "railings": len(list(getattr(canvas, "railings", []) or [])),
        "stairs": len(list(getattr(canvas, "stairs", []) or [])),
        "roofs": len(list(getattr(canvas, "roofs", []) or [])),
        "polylines": len(list(getattr(canvas, "polylines", []) or [])),
        "polyline_sets": len(polyline_sets),
        "circles": len(list(getattr(canvas, "circles", []) or [])),
        "arcs": len(list(getattr(canvas, "arcs", []) or [])),
        "dimensions": len(list(getattr(canvas, "dimensions", []) or [])),
        "dimension_chains": len(list(getattr(canvas, "dimension_chains", []) or [])),
        "texts": len(list(getattr(canvas, "texts", []) or [])),
        "blueprints": len(list(getattr(canvas, "blueprints", []) or [])),
        "groups": len(list(getattr(canvas, "groups", []) or [])),
        "custom_assets": len(list(getattr(canvas, "custom_assets", []) or [])),
    }


def _collect_levels(canvas: object) -> list[dict[str, object]]:
    result: list[dict[str, object]] = []
    for lv in getattr(canvas, "levels", []) or []:
        result.append(
            {
                "id": str(getattr(lv, "id", "")),
                "name": str(getattr(lv, "name", "")),
                "elevation_in": float(getattr(lv, "elevation", 0.0)),
                "height_in": float(getattr(lv, "height", 96.0)),
                "floor_thickness_in": float(getattr(lv, "floor_thickness", 10.0)),
            }
        )
    return result


def _collect_layers(canvas: object) -> list[dict[str, object]]:
    all_objs = _iter_layer_objects(canvas)
    counts_by_layer: dict[str, int] = {}
    for obj in all_objs:
        lid = str(getattr(obj, "layer_id", "") or "")
        counts_by_layer[lid] = counts_by_layer.get(lid, 0) + 1

    layer_manager = getattr(canvas, "layer_manager", None)
    raw_layers = (
        getattr(layer_manager, "layers", None)
        if layer_manager is not None
        else getattr(canvas, "layers", None)
    )
    layers_out: list[dict[str, object]] = []
    for layer in raw_layers or []:
        lid = str(getattr(layer, "id", ""))
        layers_out.append(
            {
                "id": lid,
                "name": str(getattr(layer, "name", "")),
                "level_id": str(getattr(layer, "level_id", "")),
                "visible": bool(getattr(layer, "visible", True)),
                "locked": bool(getattr(layer, "locked", False)),
                "opacity": round(float(getattr(layer, "opacity", 1.0)), 3),
                "object_count": counts_by_layer.get(lid, 0),
            }
        )
    return layers_out


def _summarize_selection(canvas: object, limit: int = 50) -> list[dict[str, object]]:
    summary: list[dict[str, object]] = []
    for item in list(getattr(canvas, "selected_items", []) or [])[:limit]:
        if isinstance(item, dict):
            item_type = str(item.get("type", "object") or "object")
            obj = _unwrap_opening_entry(item.get("object"))
        elif isinstance(item, tuple) and len(item) >= 2:
            item_type = str(item[0])
            obj = _unwrap_opening_entry(item[1])
        else:
            obj = _unwrap_opening_entry(item)
            item_type = type(obj).__name__.lower()
        summary.append(
            {
                "type": item_type,
                "identifier": str(getattr(obj, "identifier", "") or ""),
                "layer_id": str(getattr(obj, "layer_id", "") or ""),
                "level_id": str(getattr(obj, "level_id", "") or ""),
            }
        )
    return summary


def _sanitize_settings(config_obj: object | None) -> dict[str, object]:
    if config_obj is None:
        return {}
    out: dict[str, object] = {}
    for key in _SANITIZED_SETTINGS_KEYS:
        if hasattr(config_obj, key):
            val = getattr(config_obj, key)
            if isinstance(val, (bool, int, float, str)) or val is None:
                out[key] = val
    return out


class _BugReportDiagnosticsBase(TypedDict):
    """Required top-level fields of the structured bug report diagnostics dict."""

    timestamp_utc: str
    app: dict[str, Any]
    system: dict[str, Any]
    canvas_view: dict[str, Any]
    levels: list[dict[str, Any]]
    layers: list[dict[str, Any]]
    object_counts: dict[str, int]
    selection: list[dict[str, object]]
    settings: dict[str, object]


class BugReportDiagnostics(_BugReportDiagnosticsBase, total=False):
    """Structured diagnostics dictionary returned by :func:`collect_diagnostics`."""

    extra_notes: str


def collect_diagnostics(
    canvas: object,
    *,
    view_mode: str = "2d",
    config: object | None = None,
    current_filepath: str = "",
    window_size: tuple[int, int] | None = None,
    extra_notes: str = "",
) -> BugReportDiagnostics:
    """Collect structured system, viewport, level, layer, and object diagnostics.

    All dimensional values reported for levels follow EstiSketch internal units
    (``inches``), while personal filesystem directories and recent-file lists
    are omitted for user privacy.
    """
    layer_manager = getattr(canvas, "layer_manager", None)
    active_layer_id = (
        getattr(layer_manager, "active_layer_id", None)
        if layer_manager is not None
        else getattr(canvas, "active_layer_id", None)
    )
    cfg = config if config is not None else getattr(canvas, "config", None)

    clean_path = str(current_filepath or "").strip()
    file_name = Path(clean_path).name if clean_path else ""

    diagnostics: BugReportDiagnostics = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "app": {
            "version": __version__,
            "view_mode": str(view_mode or "2d"),
            "current_file_name": file_name,
            "has_saved_path": bool(clean_path),
            "window_size": list(window_size) if window_size is not None else None,
        },
        "system": {
            "os": platform.system(),
            "os_release": platform.release(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python_version": platform.python_version(),
            "native_3d_available": native_3d.is_native_3d_available(),
            "native_3d_version": native_3d.native_3d_version(),
            "native_3d_error": native_3d.native_3d_load_error(),
        },
        "canvas_view": {
            "tool_mode": getattr(canvas, "tool_mode", None),
            "zoom": round(float(getattr(canvas, "zoom", 1.0)), 4),
            "offset_x": round(float(getattr(canvas, "offset_x", 0.0)), 2),
            "offset_y": round(float(getattr(canvas, "offset_y", 0.0)), 2),
            "active_level_id": str(getattr(canvas, "active_level_id", "") or ""),
            "active_layer_id": str(active_layer_id or ""),
            "undo_depth": len(list(getattr(canvas, "undo_stack", []) or [])),
            "redo_depth": len(list(getattr(canvas, "redo_stack", []) or [])),
            "snap_type": str(getattr(canvas, "snap_type", "none") or "none"),
        },
        "levels": _collect_levels(canvas),
        "layers": _collect_layers(canvas),
        "object_counts": _collect_object_counts(canvas),
        "selection": _summarize_selection(canvas),
        "settings": _sanitize_settings(cfg),
    }
    if extra_notes.strip():
        diagnostics["extra_notes"] = extra_notes.strip()
    return diagnostics


def format_bug_report_markdown(
    report_input: BugReportInput,
    diagnostics: Mapping[str, object],
) -> str:
    """Format a concise GitHub-ready Markdown summary from bug report data."""
    app_info = diagnostics.get("app") if isinstance(diagnostics.get("app"), dict) else {}
    sys_info = diagnostics.get("system") if isinstance(diagnostics.get("system"), dict) else {}
    view_info = (
        diagnostics.get("canvas_view")
        if isinstance(diagnostics.get("canvas_view"), dict)
        else {}
    )
    raw_levels = diagnostics.get("levels")
    levels: list[object] = raw_levels if isinstance(raw_levels, list) else []
    raw_layers = diagnostics.get("layers")
    layers: list[object] = raw_layers if isinstance(raw_layers, list) else []
    raw_counts = diagnostics.get("object_counts")
    counts: Mapping[str, object] = raw_counts if isinstance(raw_counts, dict) else {}
    raw_selection = diagnostics.get("selection")
    selection: list[object] = raw_selection if isinstance(raw_selection, list) else []

    title = report_input.title.strip() or "(Untitled Bug Report)"
    description = report_input.description.strip() or "(No description provided.)"
    steps = report_input.steps_to_reproduce.strip() or "1. \n2. "

    lines: list[str] = [
        f"# Bug Report: {title}",
        "",
        "## Description",
        description,
        "",
        "## Steps to Reproduce",
        steps,
        "",
    ]
    crash_text = report_input.crash_log.strip()
    if crash_text:
        lines.extend(
            [
                "## Crash / Traceback Log",
                "```text",
                crash_text,
                "```",
                "",
            ]
        )
    lines.extend(
        [
            "## Environment & View State",
            "| Field | Value |",
            "| :--- | :--- |",
            f"| EstiSketch Version | `{app_info.get('version', __version__)}` |",
            f"| OS / Platform | `{sys_info.get('platform', platform.platform())}` |",
            f"| Python | `{sys_info.get('python_version', platform.python_version())}` |",
            f"| Native 3D Engine | `{sys_info.get('native_3d_available', False)}` |",
            f"| View Mode | `{app_info.get('view_mode', '2d')}` |",
            f"| Active Tool | `{view_info.get('tool_mode') or 'none'}` |",
            (
                f"| Zoom / Pan | `zoom={view_info.get('zoom', 1.0)}, "
                f"offset=({view_info.get('offset_x', 0.0)}, {view_info.get('offset_y', 0.0)})`"
            ),
            (
                f"| Active Level / Layer | `{view_info.get('active_level_id', '')}` / "
                f"`{view_info.get('active_layer_id', '')}` |"
            ),
            (
                f"| Undo / Redo Depth | `{view_info.get('undo_depth', 0)}` / "
                f"`{view_info.get('redo_depth', 0)}` |"
            ),
            "",
        ]
    )

    if levels:
        lines.extend(
            [
                "## Levels",
                "| Name | ID | Elevation (in) | Height (in) |",
                "| :--- | :--- | ---: | ---: |",
            ]
        )
        for lv in levels:
            if not isinstance(lv, dict):
                continue
            lines.append(
                f"| {lv.get('name', '')} | `{lv.get('id', '')}` | "
                f"{lv.get('elevation_in', 0.0)} | {lv.get('height_in', 96.0)} |"
            )
        lines.append("")

    if layers:
        lines.extend(
            [
                "## Layers",
                "| Name | Level ID | Visible | Locked | Opacity | Objects |",
                "| :--- | :--- | :---: | :---: | ---: | ---: |",
            ]
        )
        for layer in layers:
            if not isinstance(layer, dict):
                continue
            lines.append(
                f"| {layer.get('name', '')} | `{layer.get('level_id', '')}` | "
                f"{layer.get('visible', True)} | {layer.get('locked', False)} | "
                f"{layer.get('opacity', 1.0)} | {layer.get('object_count', 0)} |"
            )
        lines.append("")

    non_zero_counts = [f"{k}: {v}" for k, v in counts.items() if isinstance(v, int) and v > 0]
    counts_text = ", ".join(non_zero_counts) if non_zero_counts else "empty canvas"
    lines.extend(
        [
            "## Object Counts",
            counts_text,
            "",
        ]
    )

    if selection:
        lines.append(f"## Selection ({len(selection)} item(s))")
        for sel in selection[:10]:
            if not isinstance(sel, dict):
                continue
            lines.append(
                f"- `{sel.get('type', 'object')}` id=`{sel.get('identifier', '')}` "
                f"layer=`{sel.get('layer_id', '')}`"
            )
        lines.append("")

    lines.extend(
        [
            "## Bundle Contents",
            f"- Screenshot included: `{report_input.include_screenshot}`",
            f"- Project (`.esk`) included: `{report_input.include_project}`",
        ]
    )
    if report_input.crash_log.strip():
        lines.append("- Crash log included: `True`")
    return "\n".join(lines) + "\n"


def build_github_issue_url(
    report_input: BugReportInput,
    diagnostics: Mapping[str, object],
    max_body_chars: int = 3800,
) -> str:
    """Build a prefilled GitHub New Issue URL within safe query length limits."""
    title = report_input.title.strip() or "Bug report"
    body = format_bug_report_markdown(report_input, diagnostics)
    if len(body) > max_body_chars:
        notice = (
            "\n\n...(truncated for URL length — please attach your saved "
            "`estisketch_bug_report_*.zip` bundle here.)\n"
        )
        cutoff = max(0, max_body_chars - len(notice))
        body = body[:cutoff] + notice
    query = urlencode({"title": title, "body": body})
    return f"{GITHUB_ISSUES_URL}?{query}"


def default_bundle_filename(now: datetime | None = None) -> str:
    """Return the default timestamped ZIP filename for a bug report bundle."""
    stamp = (now or datetime.now()).strftime("%Y%m%d_%H%M%S")
    return f"{DEFAULT_BUNDLE_PREFIX}_{stamp}.zip"


def write_bug_report_bundle(
    output_zip_path: str | Path,
    *,
    report_input: BugReportInput,
    diagnostics: Mapping[str, object],
    screenshot_png: bytes | None = None,
    canvas: object | None = None,
    window_size: tuple[int, int] = (1024, 900),
) -> Path:
    """Write an atomic ``.zip`` bug bundle containing Markdown, JSON, and attachments.

    Args:
        output_zip_path: Destination ``.zip`` file path.
        report_input: User-entered summary, description, and attachment toggles.
        diagnostics: Structured diagnostics dict from :func:`collect_diagnostics`.
        screenshot_png: Optional raw PNG bytes of the captured viewport.
        canvas: Optional canvas used when ``report_input.include_project`` is True.
        window_size: Fallback window dimensions passed when saving ``project.esk``.

    Returns:
        Resolved ``Path`` of the written bug bundle archive.
    """
    dest = Path(output_zip_path)
    if dest.suffix.lower() != ".zip":
        dest = dest.with_suffix(".zip")
    dest.parent.mkdir(parents=True, exist_ok=True)

    markdown = format_bug_report_markdown(report_input, diagnostics)
    diag_json = json.dumps(diagnostics, indent=2, sort_keys=True, default=str)

    fd, tmp_name = tempfile.mkstemp(prefix=".bug_bundle_", suffix=".zip", dir=dest.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("report.md", markdown)
            zf.writestr("diagnostics.json", diag_json)
            if report_input.include_screenshot and screenshot_png:
                zf.writestr("screenshot.png", screenshot_png)
            if report_input.crash_log.strip():
                zf.writestr("crash.log", report_input.crash_log)
            if report_input.include_project and canvas is not None:
                with tempfile.NamedTemporaryFile(
                    prefix="bug_proj_", suffix=".esk", delete=False
                ) as esk_tmp:
                    esk_tmp_path = Path(esk_tmp.name)
                try:
                    esk_archive.save_esk_project(
                        canvas,
                        window_size[0],
                        window_size[1],
                        esk_tmp_path,
                        preview_png=screenshot_png if screenshot_png else None,
                    )
                    zf.write(esk_tmp_path, arcname="project.esk")
                finally:
                    esk_tmp_path.unlink(missing_ok=True)

        os.replace(tmp_path, dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return dest
