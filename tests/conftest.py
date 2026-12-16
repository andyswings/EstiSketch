"""Shared pytest fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_user_config(tmp_path_factory: pytest.TempPathFactory,
                         monkeypatch: pytest.MonkeyPatch) -> None:
    """Point ``config.CONFIG_FILE`` at a nonexistent temp file.

    Prevents the developer's real ``~/.config/estisketch/settings.json`` (e.g. a custom
    ``SNAP_THRESHOLD``) from changing test outcomes; tests then see ``DEFAULT_SETTINGS``.
    """
    from EstiSketch import config

    missing = Path(tmp_path_factory.mktemp("cfg")) / "settings.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(missing))
