"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
import sys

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


@pytest.fixture(autouse=True)
def _cleanup_stray_gtk_message_dialogs() -> Iterator[None]:
    """Destroy any stray visible ``Gtk.MessageDialog`` left after a test.

    Under headless X11 without DBus, cancelling/destroying a ``Gtk.FileChooserDialog``
    can emit an async error ``Gtk.MessageDialog`` that poisons
    ``find_active_modal_window()`` in subsequent tests.
    """
    yield
    gtk_mod = sys.modules.get("gi.repository.Gtk")
    if gtk_mod is None:
        return
    is_init = getattr(gtk_mod, "is_initialized", None)
    if callable(is_init) and not is_init():
        return
    glib_mod = sys.modules.get("gi.repository.GLib")
    if glib_mod is not None:
        ctx = glib_mod.MainContext.default()
        for _ in range(50):
            if not ctx.pending():
                break
            ctx.iteration(False)
    msg_cls = getattr(gtk_mod, "MessageDialog", None)
    get_toplevels = getattr(gtk_mod.Window, "get_toplevels", None)
    if msg_cls is None or not callable(get_toplevels):
        return
    model = get_toplevels()
    toplevels = [model.get_item(i) for i in range(model.get_n_items())]
    for win in toplevels:
        if isinstance(win, msg_cls) and win.get_visible():
            win.destroy()
