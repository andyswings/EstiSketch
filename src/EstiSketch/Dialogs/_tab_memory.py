"""GTK4 helpers for restoring and persisting last-used tabs across dialogs."""

from __future__ import annotations

from collections.abc import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..dialog_tab_state import get_last_dialog_tab, set_last_dialog_tab  # noqa: E402


def bind_stack_tab_memory(
    stack: Gtk.Stack,
    dialog_key: str,
    explicit_page: str | None = None,
    *,
    valid_pages: set[str] | tuple[str, ...] | None = None,
    ignore_names: tuple[str, ...] = (),
    apply_page: Callable[[str], None] | None = None,
) -> str | None:
    """Restore the last-used ``Gtk.Stack`` page and persist subsequent changes.

    When ``explicit_page`` is provided and valid, it wins over the remembered page
    (and is recorded as the new active page). Pages listed in ``ignore_names``
    (e.g. transient ``"search"`` results) are not persisted.
    """
    allowed = set(valid_pages) if valid_pages is not None else None
    restoring = True

    def _is_valid(name: str | None) -> bool:
        if not name or name in ignore_names:
            return False
        if allowed is not None and name not in allowed:
            return False
        return stack.get_child_by_name(name) is not None

    target: str | None = None
    if explicit_page and _is_valid(explicit_page):
        target = explicit_page
    else:
        saved = get_last_dialog_tab(dialog_key)
        if isinstance(saved, str) and _is_valid(saved):
            target = saved

    if target is not None:
        if apply_page is not None:
            apply_page(target)
        else:
            stack.set_visible_child_name(target)
        if explicit_page and target == explicit_page:
            set_last_dialog_tab(dialog_key, target)

    def _on_visible_child_changed(*_args: object) -> None:
        if restoring:
            return
        name = stack.get_visible_child_name()
        if _is_valid(name):
            set_last_dialog_tab(dialog_key, str(name))

    stack.connect("notify::visible-child-name", _on_visible_child_changed)
    restoring = False
    return target


def bind_notebook_tab_memory(
    notebook: Gtk.Notebook,
    dialog_key: str,
    explicit_page: int | None = None,
) -> int | None:
    """Restore the last-used ``Gtk.Notebook`` page index and persist changes.

    Guards against teardown signals so closing a dialog does not overwrite the
    remembered page index with ``0``.
    """
    n_pages = notebook.get_n_pages()
    closing = [False]
    restoring = True

    target: int | None = None
    if explicit_page is not None and 0 <= explicit_page < n_pages:
        target = explicit_page
    else:
        saved = get_last_dialog_tab(dialog_key)
        if isinstance(saved, int) and not isinstance(saved, bool) and 0 <= saved < n_pages:
            target = saved

    if target is not None:
        notebook.set_current_page(target)
        if explicit_page is not None and target == explicit_page:
            set_last_dialog_tab(dialog_key, target)

    def _on_switch_page(_nb: Gtk.Notebook, _page: Gtk.Widget, page_num: int) -> None:
        if restoring or closing[0]:
            return
        try:
            in_destr = hasattr(notebook, "in_destruction") and notebook.in_destruction()
            if in_destr:
                closing[0] = True
                return
            count = notebook.get_n_pages()
        except (RuntimeError, TypeError):
            closing[0] = True
            return
        if 0 <= page_num < count:
            set_last_dialog_tab(dialog_key, int(page_num))

    def _on_destroy(*_args: object) -> None:
        closing[0] = True

    notebook.connect("switch-page", _on_switch_page)
    notebook.connect("destroy", _on_destroy)
    restoring = False
    return target
