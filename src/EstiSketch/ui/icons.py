"""Helpers for loading theme-adaptive GTK4 symbolic UI icons."""

from __future__ import annotations

import os
from pathlib import Path

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402

ICONS_DIR: Path = Path(__file__).resolve().parent.parent / "Icons"
UI_ICON_PREFIX: str = "estisketch-"


def ui_icon_name(name: str) -> str:
    """Return the namespaced GTK icon-theme name for a logical UI icon key.

    Args:
        name: Logical icon key (for example ``"draw_walls"`` or ``"help"``), or
            an already-namespaced ``"estisketch-...-symbolic"`` name.

    Returns:
        Namespaced symbolic icon name such as ``"estisketch-draw-walls-symbolic"``.
    """
    cleaned = name.strip()
    if cleaned.startswith(UI_ICON_PREFIX) and cleaned.endswith("-symbolic"):
        return cleaned
    if cleaned.endswith(".svg"):
        cleaned = cleaned[:-4]
    elif cleaned.endswith(".png"):
        cleaned = cleaned[:-4]
    if cleaned.endswith("-symbolic"):
        cleaned = cleaned[:-9]
    slug = cleaned.replace("_", "-")
    return f"{UI_ICON_PREFIX}{slug}-symbolic"


def ui_icon_path(name: str) -> Path:
    """Return the filesystem path for a namespaced UI symbolic SVG icon.

    Args:
        name: Logical icon key or namespaced symbolic icon name.

    Returns:
        Path to ``src/EstiSketch/Icons/<icon_name>.svg``.
    """
    return ICONS_DIR / f"{ui_icon_name(name)}.svg"


def ensure_icon_theme_registered(display: Gdk.Display | None = None) -> bool:
    """Ensure ``src/EstiSketch/Icons`` is in the active GTK4 ``IconTheme`` path.

    Args:
        display: Optional GDK display. Falls back to ``Gdk.Display.get_default()``.

    Returns:
        ``True`` if a display was available and the path is registered, else ``False``.
    """
    target_display = display or Gdk.Display.get_default()
    if target_display is None:
        return False
    icon_theme = Gtk.IconTheme.get_for_display(target_display)
    icons_str = str(ICONS_DIR)
    existing = set(icon_theme.get_search_path() or ())
    if icons_str not in existing:
        icon_theme.add_search_path(icons_str)
    return True


def create_ui_icon(name: str, pixel_size: int = 24) -> Gtk.Image:
    """Create a theme-adaptive ``Gtk.Image`` for a built-in UI icon.

    Prefers the namespaced symbolic SVG loaded via ``Gtk.IconTheme`` so GTK4
    automatically recolors the icon for both light and dark themes. Falls back
    gracefully to a legacy PNG or raw icon-theme name if the SVG is absent.

    Args:
        name: Logical icon key (e.g. ``"draw_walls"``) or namespaced icon name.
        pixel_size: Requested icon size in logical pixels.

    Returns:
        Configured ``Gtk.Image`` widget.
    """
    ensure_icon_theme_registered()
    svg_path = ui_icon_path(name)
    if svg_path.is_file():
        image = Gtk.Image.new_from_icon_name(ui_icon_name(name))
        image.set_pixel_size(pixel_size)
        image.connect(
            "realize",
            lambda widget: ensure_icon_theme_registered(widget.get_display()),
        )
        return image

    legacy_png = ICONS_DIR / f"{name}.png"
    if legacy_png.is_file():
        image = Gtk.Image.new_from_file(str(legacy_png))
        image.set_pixel_size(pixel_size)
        return image

    image = Gtk.Image.new_from_icon_name(name)
    image.set_pixel_size(pixel_size)
    return image


def create_icon_from_path(
    path: str | os.PathLike[str],
    pixel_size: int = 24,
) -> Gtk.Image:
    """Create a ``Gtk.Image`` from a filesystem icon path.

    Symbolic SVGs (ending with ``-symbolic.svg``) are loaded via
    ``Gtk.IconPaintable.new_for_file`` so GTK4 applies symbolic recoloring in
    both light and dark themes.

    Args:
        path: Absolute or relative path to the icon file.
        pixel_size: Requested icon size in logical pixels.

    Returns:
        Configured ``Gtk.Image`` widget.
    """
    path_str = os.fspath(path)
    if path_str.endswith("-symbolic.svg"):
        paintable = Gtk.IconPaintable.new_for_file(
            Gio.File.new_for_path(path_str),
            pixel_size,
            1,
        )
        image = Gtk.Image.new_from_paintable(paintable)
        image.set_pixel_size(pixel_size)
        return image

    image = Gtk.Image.new_from_file(path_str)
    image.set_pixel_size(pixel_size)
    return image
