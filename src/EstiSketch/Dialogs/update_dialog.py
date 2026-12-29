"""GTK4 update notification and manual update-status dialogs for EstiSketch."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from ..pro_license_migration import (  # noqa: E402
    detect_active_pro_license_for_major,
    major_version_of,
)
from ..update_checker import (  # noqa: E402
    ReleaseInfo,
    UpdateCheckResult,
    upgrade_guidance_text,
)
from ..version import DOWNLOAD_PAGE_URL, RELEASES_PAGE_URL  # noqa: E402
from .url_launcher import open_external_url  # noqa: E402
from .window_utils import present_child_window  # noqa: E402


def _attach_close_hygiene(dlg: Gtk.Window) -> None:
    """Release modal grab on close and allow dismissing ``dlg`` with Escape."""
    def _on_close_request(*_args: object) -> bool:
        dlg.set_modal(False)
        dlg.set_transient_for(None)
        return False

    def _on_key_pressed(
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            dlg.close()
            return True
        return False

    dlg.connect("close-request", _on_close_request)
    key_ctrl = Gtk.EventControllerKey.new()
    key_ctrl.connect("key-pressed", _on_key_pressed)
    dlg.add_controller(key_ctrl)


class UpdateNotificationDialog(Gtk.Window):
    """Non-intrusive modal-friendly dialog notifying users of a newer EstiSketch release."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        current_version: str,
        release: ReleaseInfo,
        *,
        on_skip_version: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(
            title=f"Update Available — EstiSketch {release.version}",
            transient_for=parent,
        )
        self.set_default_size(480, 320)
        self.set_resizable(False)
        self.release = release
        self._on_skip_version = on_skip_version

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(16)
        root.set_margin_bottom(14)
        root.set_margin_start(18)
        root.set_margin_end(18)
        self.set_child(root)

        header = Gtk.Label(
            label=f"EstiSketch {release.version} is Available",
            xalign=0.0,
        )
        header.add_css_class("title-2")
        root.append(header)

        subtitle = Gtk.Label(
            label=f"Installed version: {current_version}  →  Latest version: {release.version}",
            xalign=0.0,
        )
        subtitle.add_css_class("dim-label")
        root.append(subtitle)

        if release.summary:
            notes_frame = Gtk.Frame(label="What's New")
            notes_scroll = Gtk.ScrolledWindow()
            notes_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
            notes_scroll.set_min_content_height(110)
            notes_scroll.set_max_content_height(170)

            notes_lbl = Gtk.Label(label=release.summary, xalign=0.0, yalign=0.0)
            notes_lbl.set_wrap(True)
            notes_lbl.set_selectable(True)
            notes_lbl.set_margin_top(8)
            notes_lbl.set_margin_bottom(8)
            notes_lbl.set_margin_start(10)
            notes_lbl.set_margin_end(10)
            notes_scroll.set_child(notes_lbl)
            notes_frame.set_child(notes_scroll)
            root.append(notes_frame)

        has_pro = False
        try:
            has_pro = (
                detect_active_pro_license_for_major(major_version_of(current_version))
                is not None
            )
        except (ValueError, OSError):
            has_pro = False

        guidance = Gtk.Label(
            label=upgrade_guidance_text(
                current_version=current_version,
                target_version=release.version,
                has_pro_license=has_pro,
            ),
            xalign=0.0,
            wrap=True,
        )
        guidance.add_css_class("dim-label")
        root.append(guidance)

        links_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rel_btn = Gtk.Button(label="View Release Notes on GitHub")
        rel_btn.add_css_class("flat")
        rel_btn.connect("clicked", self._on_release_notes_clicked)
        links_row.append(rel_btn)
        root.append(links_row)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.skip_btn = Gtk.Button(label="Skip This Version")
        self.skip_btn.connect("clicked", self._on_skip_clicked)
        footer.append(self.skip_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)

        self.later_btn = Gtk.Button(label="Remind Me Later")
        self.later_btn.connect("clicked", lambda _b: self.close())
        footer.append(self.later_btn)

        self.download_btn = Gtk.Button(label="Download Update")
        self.download_btn.add_css_class("suggested-action")
        self.download_btn.connect("clicked", self._on_download_clicked)
        footer.append(self.download_btn)
        root.append(footer)
        _attach_close_hygiene(self)

    def _on_release_notes_clicked(self, _btn: Gtk.Button) -> None:
        open_external_url(self.release.release_url or RELEASES_PAGE_URL, self)

    def _on_download_clicked(self, _btn: Gtk.Button) -> None:
        target = self.release.download_url or self.release.release_url or DOWNLOAD_PAGE_URL
        open_external_url(target, self)
        self.close()

    def _on_skip_clicked(self, _btn: Gtk.Button) -> None:
        if callable(self._on_skip_version):
            self._on_skip_version(self.release.version)
        self.close()


def show_update_status_dialog(
    parent: Gtk.Window | None,
    result: UpdateCheckResult,
) -> Gtk.Window:
    """Display an informational dialog after a manual update check when no update applies."""
    if result.error:
        title = "Update Check Unavailable"
        heading = "Could not check for updates right now."
        detail = (
            f"Details: {result.error}\n"
            f"Installed version: {result.current_version}"
        )
    else:
        title = "EstiSketch Is Up to Date"
        heading = f"You are up to date (EstiSketch {result.current_version})."
        detail = "No newer stable release was found."

    dlg = Gtk.Window(title=title, transient_for=parent)
    dlg.set_default_size(420, 175)
    dlg.set_resizable(False)

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    root.set_margin_top(16)
    root.set_margin_bottom(14)
    root.set_margin_start(18)
    root.set_margin_end(18)
    dlg.set_child(root)

    h_lbl = Gtk.Label(label=heading, xalign=0.0, wrap=True)
    h_lbl.add_css_class("heading")
    root.append(h_lbl)

    d_lbl = Gtk.Label(label=detail, xalign=0.0, wrap=True)
    d_lbl.add_css_class("dim-label")
    root.append(d_lbl)

    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    releases_btn = Gtk.Button(label="Open Releases Page")
    releases_btn.add_css_class("flat")
    releases_btn.connect(
        "clicked",
        lambda _b: open_external_url(RELEASES_PAGE_URL, dlg),
    )
    footer.append(releases_btn)

    spacer = Gtk.Box()
    spacer.set_hexpand(True)
    footer.append(spacer)

    ok_btn = Gtk.Button(label="OK")
    ok_btn.add_css_class("suggested-action")
    ok_btn.connect("clicked", lambda _b: dlg.close())
    footer.append(ok_btn)
    root.append(footer)

    _attach_close_hygiene(dlg)
    present_child_window(dlg, parent)
    return dlg
