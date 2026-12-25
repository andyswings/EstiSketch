"""Headless persistence for last-used tabs/pages across tabbed dialogs.

Stores per-dialog active tab identifiers inside the user's writable EstiSketch
configuration directory (``dialog_tabs.json``) so reopening Settings or other
tabbed dialogs restores the user's last-selected page while honoring explicit
deep-link targets.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import warnings

from . import config

DIALOG_TABS_FILENAME = "dialog_tabs.json"
_cache: dict[str, str | int] | None = None


def get_dialog_tabs_path() -> Path:
    """Return the path to ``dialog_tabs.json`` inside the user config directory."""
    return Path(config.get_config_dir()) / DIALOG_TABS_FILENAME


def _load_tabs() -> dict[str, str | int]:
    """Load and cache stored tab selections from disk."""
    global _cache
    if _cache is not None:
        return _cache
    path = get_dialog_tabs_path()
    data: dict[str, str | int] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, val in raw.items():
                    if isinstance(key, str) and isinstance(val, (str, int)):
                        if not isinstance(val, bool):
                            data[key] = val
        except (OSError, ValueError, TypeError) as exc:
            warnings.warn(
                f"Failed to read dialog tab state from {path}: {exc}",
                UserWarning,
                stacklevel=2,
            )
    _cache = data
    return _cache


def _save_tabs(data: dict[str, str | int]) -> None:
    """Atomically write ``data`` to ``dialog_tabs.json``."""
    path = get_dialog_tabs_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix="dialog_tabs_",
            suffix=".tmp",
            dir=str(path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(tmp_name, path)
        except BaseException:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
    except OSError as exc:
        warnings.warn(
            f"Failed to save dialog tab state to {path}: {exc}",
            UserWarning,
            stacklevel=2,
        )


def get_last_dialog_tab(dialog_key: str) -> str | int | None:
    """Return the last recorded tab name or page index for ``dialog_key``."""
    if not dialog_key:
        return None
    return _load_tabs().get(dialog_key)


def set_last_dialog_tab(dialog_key: str, tab: str | int) -> None:
    """Persist ``tab`` (page name or 0-based index) as the last tab for ``dialog_key``."""
    if not dialog_key or isinstance(tab, bool):
        return
    if not isinstance(tab, (str, int)):
        return
    data = _load_tabs()
    if data.get(dialog_key) == tab:
        return
    data[dialog_key] = tab
    _save_tabs(data)


def clear_dialog_tab_cache() -> None:
    """Drop the in-memory cache so the next read reloads from disk."""
    global _cache
    _cache = None
