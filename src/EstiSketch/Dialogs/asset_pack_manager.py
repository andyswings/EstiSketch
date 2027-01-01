"""Reusable GTK4 `.esk-pack` asset pack manager panel and standalone dialog."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from ..asset_packs import (  # noqa: E402
    CURATED_RELEASE_PACKS,
    PackMetadata,
    discover_installed_packs,
    install_esk_pack,
    set_pack_enabled,
    uninstall_esk_pack,
)
from .file_dialogs import open_file_dialog  # noqa: E402
from .url_launcher import open_external_url  # noqa: E402


class AssetPacksPanel(Gtk.Box):
    """Reusable widget for installing, toggling, and removing `.esk-pack` libraries."""

    def __init__(
        self,
        parent: Gtk.Window | None = None,
        *,
        config_dir: str | Path | None = None,
        config_ns: object | None = None,
        on_packs_changed: Callable[[], object] | None = None,
    ) -> None:
        """Create an asset pack management panel."""
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self._parent_window = parent
        self._config_dir = config_dir
        self._config_ns = config_ns
        self._on_packs_changed = on_packs_changed
        self._installed_packs: list[PackMetadata] = []

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.install_btn = Gtk.Button(label="Install .esk-pack File...")
        self.install_btn.add_css_class("suggested-action")
        self.install_btn.connect("clicked", self._on_install_clicked)
        actions.append(self.install_btn)

        refresh_btn = Gtk.Button(label="Refresh")
        refresh_btn.connect("clicked", lambda _b: self.refresh())
        actions.append(refresh_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions.append(spacer)

        self.count_lbl = Gtk.Label(label="", xalign=1.0)
        self.count_lbl.add_css_class("dim-label")
        actions.append(self.count_lbl)
        self.append(actions)

        inst_frame = Gtk.Frame(label="Installed Asset Packs")
        inst_scroll = Gtk.ScrolledWindow()
        inst_scroll.set_vexpand(True)
        inst_scroll.set_min_content_height(150)
        inst_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.packs_listbox = Gtk.ListBox()
        self.packs_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        inst_scroll.set_child(self.packs_listbox)
        inst_frame.set_child(inst_scroll)
        inst_frame.set_vexpand(True)
        self.append(inst_frame)

        curated_frame = Gtk.Frame(label="Optional Downloadable Release Packs")
        curated_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        curated_box.set_margin_top(6)
        curated_box.set_margin_bottom(6)
        curated_box.set_margin_start(8)
        curated_box.set_margin_end(8)
        for entry in CURATED_RELEASE_PACKS:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)
            title = Gtk.Label(label=f"{entry.name} ({entry.license})", xalign=0.0)
            title.add_css_class("heading")
            info.append(title)
            desc = Gtk.Label(label=entry.description, xalign=0.0, wrap=True)
            desc.add_css_class("dim-label")
            info.append(desc)
            row.append(info)
            dl_btn = Gtk.Button(label="Open Releases")
            dl_btn.connect(
                "clicked",
                lambda _b, url=entry.releases_url: open_external_url(url, self._parent_window),
            )
            row.append(dl_btn)
            curated_box.append(row)
        curated_frame.set_child(curated_box)
        self.append(curated_frame)

        self.status_lbl = Gtk.Label(
            label="Asset packs install under your EstiSketch user config directory.",
            xalign=0.0,
            wrap=True,
        )
        self.status_lbl.add_css_class("dim-label")
        self.append(self.status_lbl)

        self.refresh()

    def _notify_changed(self) -> None:
        if callable(self._on_packs_changed):
            self._on_packs_changed()

    def _on_install_clicked(self, _btn: Gtk.Button) -> None:
        filt = Gtk.FileFilter()
        filt.set_name("EstiSketch Asset Packs (*.esk-pack, *.zip)")
        filt.add_pattern("*.esk-pack")
        filt.add_pattern("*.zip")
        open_file_dialog(
            self._parent_window,
            "Select .esk-pack Asset Pack",
            [filt],
            self.install_pack_from_path,
            default_filter=filt,
        )

    def install_pack_from_path(self, path: str | Path) -> PackMetadata | None:
        """Install an `.esk-pack` file, refresh UI, and notify host listeners."""
        try:
            meta = install_esk_pack(
                path, config_dir=self._config_dir, config_ns=self._config_ns
            )
        except (OSError, ValueError) as exc:
            self.status_lbl.set_text(f"Install failed: {exc}")
            return None
        self.status_lbl.set_text(
            f"Installed '{meta.name}' v{meta.version} ({meta.asset_count} assets)."
        )
        self.refresh()
        self._notify_changed()
        return meta

    def toggle_pack(self, pack_id: str, enabled: bool) -> None:
        """Enable or disable ``pack_id`` and notify host listeners."""
        set_pack_enabled(
            pack_id, enabled, config_dir=self._config_dir, config_ns=self._config_ns
        )
        state = "enabled" if enabled else "disabled"
        self.status_lbl.set_text(f"Asset pack '{pack_id}' {state}.")
        self.refresh()
        self._notify_changed()

    def remove_pack(self, pack_id: str) -> bool:
        """Uninstall ``pack_id`` and notify host listeners."""
        removed = uninstall_esk_pack(
            pack_id, config_dir=self._config_dir, config_ns=self._config_ns
        )
        if removed:
            self.status_lbl.set_text(f"Uninstalled asset pack '{pack_id}'.")
            self.refresh()
            self._notify_changed()
        return removed

    def refresh(self) -> None:
        """Reload installed pack rows from disk."""
        child = self.packs_listbox.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.packs_listbox.remove(child)
            child = nxt

        packs = discover_installed_packs(config_dir=self._config_dir)
        self._installed_packs = list(packs)
        self.count_lbl.set_text(f"{len(packs)} installed")

        if not packs:
            empty_row = Gtk.ListBoxRow()
            empty_lbl = Gtk.Label(
                label="No .esk-pack libraries installed yet. Click 'Install .esk-pack File...'.",
                xalign=0.0,
                wrap=True,
            )
            empty_lbl.add_css_class("dim-label")
            empty_lbl.set_margin_top(12)
            empty_lbl.set_margin_bottom(12)
            empty_lbl.set_margin_start(10)
            empty_lbl.set_margin_end(10)
            empty_row.set_child(empty_lbl)
            self.packs_listbox.append(empty_row)
            return

        for meta in packs:
            row = Gtk.ListBoxRow()
            hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            hbox.set_margin_top(6)
            hbox.set_margin_bottom(6)
            hbox.set_margin_start(8)
            hbox.set_margin_end(8)

            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            info.set_hexpand(True)
            title = Gtk.Label(label=f"{meta.name}  v{meta.version}", xalign=0.0)
            title.add_css_class("heading")
            info.append(title)
            sub_parts = [f"{meta.asset_count} assets", meta.license]
            if meta.author:
                sub_parts.append(f"by {meta.author}")
            sub = Gtk.Label(label="  \u00b7  ".join(sub_parts), xalign=0.0)
            sub.add_css_class("dim-label")
            info.append(sub)
            hbox.append(info)

            switch = Gtk.Switch()
            switch.set_valign(Gtk.Align.CENTER)
            switch.set_active(meta.enabled)
            switch.set_tooltip_text("Enable or disable this asset pack")
            switch.connect(
                "state-set",
                lambda _sw, active, pid=meta.pack_id: self._on_switch_toggled(pid, bool(active)),
            )
            hbox.append(switch)

            rm_btn = Gtk.Button(label="Uninstall")
            rm_btn.set_valign(Gtk.Align.CENTER)
            rm_btn.connect("clicked", lambda _b, pid=meta.pack_id: self.remove_pack(pid))
            hbox.append(rm_btn)

            row.set_child(hbox)
            self.packs_listbox.append(row)

    def _on_switch_toggled(self, pack_id: str, active: bool) -> bool:
        self.toggle_pack(pack_id, active)
        return False


class AssetPackManagerDialog(Gtk.Window):
    """Non-modal standalone dialog hosting :class:`AssetPacksPanel`."""

    def __init__(
        self,
        parent: Gtk.Window | None = None,
        *,
        config_dir: str | Path | None = None,
        config_ns: object | None = None,
        on_packs_changed: Callable[[], object] | None = None,
    ) -> None:
        """Create the standalone Asset Pack Manager window."""
        super().__init__(title="Manage 3D Asset Packs (.esk-pack)")
        if parent is not None:
            self.set_transient_for(parent)
        self.set_modal(False)
        self.set_default_size(680, 500)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        self.panel = AssetPacksPanel(
            parent=self,
            config_dir=config_dir,
            config_ns=config_ns,
            on_packs_changed=on_packs_changed,
        )
        self.panel.set_vexpand(True)
        root.append(self.panel)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)
        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        footer.append(close_btn)
        root.append(footer)
