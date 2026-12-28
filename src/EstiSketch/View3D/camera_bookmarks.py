"""Headless per-project named 3D camera view bookmark helpers.

Stores saved camera views inside ``canvas.views_3d["saved_views"]`` so bookmarks
persist cleanly in both ``.esk`` archives (``views.json``) and standalone ``.xml``
project files (``<Views3D>``). Zero GTK/Cairo imports.
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..Canvas.utils import generate_identifier


def _ensure_views_dict(canvas: object) -> dict[str, object]:
    """Return a mutable ``canvas.views_3d`` dictionary, initializing one if absent."""
    raw = getattr(canvas, "views_3d", None)
    if not isinstance(raw, dict):
        views: dict[str, object] = {}
        setattr(canvas, "views_3d", views)
        return views
    return raw


def _notify_dirty(canvas: object) -> None:
    """Emit ``content-changed`` when running on a live canvas widget."""
    emit = getattr(canvas, "emit", None)
    if callable(emit):
        emit("content-changed")


def normalize_saved_views(raw: object) -> list[dict[str, object]]:
    """Validate and copy a raw ``saved_views`` sequence into a clean list of dicts."""
    if not isinstance(raw, (list, tuple)):
        return []
    cleaned: list[dict[str, object]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            continue
        cam_json = str(item.get("camera_state_json") or "").strip()
        if not cam_json:
            continue
        view_id = str(item.get("view_id") or "").strip()
        if not view_id or view_id in seen_ids:
            view_id = generate_identifier("view3d")
        seen_ids.add(view_id)
        name = str(item.get("name") or f"View {idx}").strip() or f"View {idx}"
        entry = dict(item)
        entry["view_id"] = view_id
        entry["name"] = name
        entry["camera_state_json"] = cam_json
        cleaned.append(entry)
    return cleaned


def list_builtin_camera_bookmarks(canvas: object) -> list[dict[str, object]]:
    """Return normalized saved 3D camera bookmarks stored on ``canvas.views_3d``."""
    raw_views = getattr(canvas, "views_3d", None)
    if not isinstance(raw_views, dict):
        return []
    return normalize_saved_views(raw_views.get("saved_views"))


def save_builtin_camera_bookmark(
    canvas: object,
    name: str,
    payload: dict[str, object],
) -> dict[str, object]:
    """Create or update a named 3D camera bookmark inside ``canvas.views_3d``.

    Args:
        canvas: Project canvas object holding ``views_3d``.
        name: Display name for the bookmark (auto-named ``View N`` if blank).
        payload: Captured camera state dictionary containing ``camera_state_json``.

    Returns:
        The saved bookmark dictionary (including ``view_id``, ``name``, and ``saved_at_utc``).

    Raises:
        ValueError: If ``payload`` does not include a non-empty ``camera_state_json``.
    """
    cam_json = str(payload.get("camera_state_json") or "").strip()
    if not cam_json:
        raise ValueError("Cannot save camera bookmark without camera_state_json")

    views_dict = _ensure_views_dict(canvas)
    bookmarks = normalize_saved_views(views_dict.get("saved_views"))

    clean_name = str(name or "").strip()
    if not clean_name:
        existing_names = {str(b.get("name") or "").lower() for b in bookmarks}
        num = len(bookmarks) + 1
        while f"view {num}" in existing_names:
            num += 1
        clean_name = f"View {num}"

    target_key = clean_name.lower()
    existing_idx = next(
        (i for i, bm in enumerate(bookmarks) if str(bm.get("name") or "").strip().lower() == target_key),
        None,
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    entry: dict[str, object] = dict(payload)
    entry["camera_state_json"] = cam_json
    entry["name"] = clean_name
    entry["saved_at_utc"] = now_iso

    if existing_idx is not None:
        entry["view_id"] = str(bookmarks[existing_idx].get("view_id") or generate_identifier("view3d"))
        bookmarks[existing_idx] = entry
    else:
        entry["view_id"] = generate_identifier("view3d")
        bookmarks.append(entry)

    views_dict["saved_views"] = bookmarks
    _notify_dirty(canvas)
    return dict(entry)


def delete_builtin_camera_bookmark(canvas: object, view_id: str) -> bool:
    """Delete the saved 3D camera bookmark matching ``view_id`` from ``canvas.views_3d``.

    Returns:
        ``True`` if a bookmark was removed, else ``False``.
    """
    target = str(view_id or "").strip()
    if not target:
        return False
    raw_views = getattr(canvas, "views_3d", None)
    if not isinstance(raw_views, dict):
        return False
    bookmarks = normalize_saved_views(raw_views.get("saved_views"))
    kept = [bm for bm in bookmarks if str(bm.get("view_id") or "") != target]
    if len(kept) == len(bookmarks):
        return False
    raw_views["saved_views"] = kept
    _notify_dirty(canvas)
    return True
