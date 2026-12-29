"""GTK4 Add-on Manager dialog for browsing, installing, toggling, and removing add-ons."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import threading
from types import SimpleNamespace
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from .. import config as app_config  # noqa: E402
from ..plugins.installer import (  # noqa: E402
    CatalogAddonEntry,
    InstallResult,
    check_host_version_compatibility,
    discover_installed_manifests,
    fetch_addon_catalog,
    install_from_local_path,
    install_from_url,
    uninstall_addon,
)
from ..plugins.manager import PluginManager, PluginRecord, get_user_plugins_dir  # noqa: E402
from ..version import DOWNLOAD_PAGE_URL, WEBSITE_URL, __version__  # noqa: E402
from ._tab_memory import bind_stack_tab_memory  # noqa: E402
from .asset_pack_manager import AssetPacksPanel  # noqa: E402
from .url_launcher import open_external_url  # noqa: E402
from .window_utils import release_file_dialog, retain_file_dialog  # noqa: E402


def present_host_upgrade_dialog(
    parent: Gtk.Window | None,
    addon_name: str,
    required_version: str,
    *,
    current_version: str = __version__,
) -> Gtk.AlertDialog:
    """Present a friendly GTK4 dialog prompting the user to update EstiSketch."""
    alert = Gtk.AlertDialog()
    alert.set_message(f"Update EstiSketch to Use {addon_name}")
    alert.set_detail(
        f"'{addon_name}' requires EstiSketch v{required_version} or newer "
        f"(currently running v{current_version}).\n\n"
        "Updating EstiSketch is free and keeps all your projects and add-ons."
    )
    alert.set_buttons(["Later", "Download Update"])
    alert.set_cancel_button(0)
    alert.set_default_button(1)

    def _on_response(dlg: Gtk.AlertDialog, result: Gio.AsyncResult) -> None:
        try:
            choice = dlg.choose_finish(result)
        except GLib.Error:
            return
        if choice == 1:
            open_external_url(DOWNLOAD_PAGE_URL, parent)

    alert.choose(parent, None, _on_response)
    return alert


@dataclass(frozen=True)
class _DisplayAddonRow:
    """Unified UI view-model combining runtime plugin records and pending installs."""

    addon_id: str
    name: str
    version: str
    description: str
    source: str
    install_path: Path | None
    enabled: bool
    status_label: str
    error: str | None = None
    requires_host_version: str | None = None


class AddonManagerDialog(Gtk.Window):
    """Non-modal dialog for managing installed and downloadable EstiSketch add-ons."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        plugin_manager: PluginManager | None,
        config_ns: SimpleNamespace,
        *,
        plugins_dir: Path | None = None,
        on_plugins_changed: Callable[[], object] | None = None,
        on_packs_changed: Callable[[], object] | None = None,
        on_open_website: Callable[[], None] | None = None,
    ) -> None:
        """Create the Add-on Manager dialog.

        Args:
            parent: Owning main application window, if any.
            plugin_manager: Active ``PluginManager`` instance for status lookup.
            config_ns: Mutable runtime configuration namespace.
            plugins_dir: Optional override for the writable user plugins directory.
            on_plugins_changed: Optional host callback that reloads plugins live
                (unloading/re-registering actions, menus, and toolbar buttons).
            on_open_website: Optional callback invoked when the user clicks
                ``Visit estisketch.com``.
        """
        super().__init__(title="Add-on Manager")
        self._parent_window: Gtk.Window | None = parent
        if parent is not None:
            self.set_transient_for(parent)
        self.set_modal(False)
        self.set_default_size(740, 540)
        self.connect("close-request", self._on_close_request)

        self._plugin_manager = plugin_manager
        self._config = config_ns
        self._plugins_dir = (
            plugins_dir if plugins_dir is not None else get_user_plugins_dir()
        )
        self._on_plugins_changed = on_plugins_changed
        self._on_packs_changed = on_packs_changed
        self._on_open_website = on_open_website
        self._catalog_entries: list[CatalogAddonEntry] = []

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)
        self.set_child(root)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        switcher = Gtk.StackSwitcher()
        switcher.set_halign(Gtk.Align.START)
        header.append(switcher)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        header.append(spacer)
        self._website_btn = Gtk.Button()
        site_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        site_box.append(Gtk.Image.new_from_icon_name("web-browser-symbolic"))
        site_box.append(Gtk.Label(label="Visit estisketch.com"))
        self._website_btn.set_child(site_box)
        self._website_btn.set_tooltip_text(
            "Visit https://estisketch.com to browse and download add-ons (including EstiSketch Pro)"
        )
        self._website_btn.connect("clicked", self._on_visit_website_clicked)
        header.append(self._website_btn)
        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        header.append(close_btn)
        root.append(header)

        self._banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._banner.set_margin_top(2)
        self._banner.set_margin_bottom(2)
        self._banner_label = Gtk.Label(
            label="Changes saved. Restart EstiSketch to apply add-on changes."
        )
        self._banner_label.set_xalign(0.0)
        self._banner_label.set_wrap(True)
        self._banner.append(self._banner_label)
        self._banner.set_visible(False)
        root.append(self._banner)

        self._stack = Gtk.Stack()
        self._stack.set_vexpand(True)
        switcher.set_stack(self._stack)
        root.append(self._stack)

        installed_page = self._build_installed_tab()
        self._stack.add_titled(installed_page, "installed", "Installed Add-ons")

        browse_page = self._build_browse_tab()
        self._stack.add_titled(browse_page, "browse", "Browse & Install")

        self.asset_packs_panel = AssetPacksPanel(
            parent=self,
            config_ns=self._config,
            on_packs_changed=self._on_packs_changed,
        )
        self.asset_packs_panel.set_margin_top(6)
        self._stack.add_titled(self.asset_packs_panel, "asset_packs", "Asset Packs")

        bind_stack_tab_memory(self._stack, "estisketch.addon_manager")

        self._status_bar = Gtk.Label(label="")
        self._status_bar.set_xalign(0.0)
        self._status_bar.add_css_class("dim-label")
        self._status_bar.set_wrap(True)
        root.append(self._status_bar)

        self.refresh_installed_list()

    def _build_installed_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        folder_btn = Gtk.Button(label="Install from Folder...")
        folder_btn.connect("clicked", self._on_install_folder_clicked)
        actions.append(folder_btn)

        file_btn = Gtk.Button(label="Install from Archive / .py...")
        file_btn.connect("clicked", self._on_install_file_clicked)
        actions.append(file_btn)

        open_dir_btn = Gtk.Button(label="Open Plugins Folder")
        open_dir_btn.connect("clicked", self._on_open_plugins_folder)
        actions.append(open_dir_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        actions.append(spacer)

        if self._on_plugins_changed is not None:
            reload_btn = Gtk.Button(label="Reload All")
            reload_btn.set_tooltip_text("Unload and reload active add-ons without restarting")
            reload_btn.connect("clicked", self._on_reload_all_clicked)
            actions.append(reload_btn)

        refresh_btn = Gtk.Button(label="Refresh")
        refresh_btn.connect("clicked", lambda _b: self.refresh_installed_list())
        actions.append(refresh_btn)
        box.append(actions)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        self._installed_listbox = Gtk.ListBox()
        self._installed_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._installed_listbox.add_css_class("boxed-list")
        scrolled.set_child(self._installed_listbox)
        box.append(scrolled)
        return box

    def _build_browse_tab(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)

        url_frame = Gtk.Frame(label="Install Direct from URL (.zip, .whl, .tar.gz, .py)")
        url_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        url_box.set_margin_top(8)
        url_box.set_margin_bottom(8)
        url_box.set_margin_start(8)
        url_box.set_margin_end(8)
        self._direct_url_entry = Gtk.Entry()
        self._direct_url_entry.set_hexpand(True)
        self._direct_url_entry.set_placeholder_text(
            "https://example.com/releases/my-estisketch-addon.zip"
        )
        url_box.append(self._direct_url_entry)
        self._direct_url_btn = Gtk.Button(label="Download & Install")
        self._direct_url_btn.add_css_class("suggested-action")
        self._direct_url_btn.connect("clicked", self._on_install_direct_url_clicked)
        url_box.append(self._direct_url_btn)
        url_frame.set_child(url_box)
        box.append(url_frame)

        catalog_frame = Gtk.Frame(label="Add-on Registry Catalog")
        catalog_frame.set_vexpand(True)
        catalog_vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        catalog_vbox.set_margin_top(8)
        catalog_vbox.set_margin_bottom(8)
        catalog_vbox.set_margin_start(8)
        catalog_vbox.set_margin_end(8)

        reg_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        reg_label = Gtk.Label(label="Registry URL:")
        reg_row.append(reg_label)
        self._registry_entry = Gtk.Entry()
        self._registry_entry.set_hexpand(True)
        raw_reg = getattr(
            self._config,
            "ADDON_REGISTRY_URL",
            app_config.DEFAULT_ADDON_REGISTRY_URL,
        )
        initial_reg = str(raw_reg if raw_reg else app_config.DEFAULT_ADDON_REGISTRY_URL)
        self._registry_entry.set_text(initial_reg)
        reg_row.append(self._registry_entry)

        self._fetch_btn = Gtk.Button(label="Fetch Catalog")
        self._fetch_btn.connect("clicked", self._on_fetch_catalog_clicked)
        reg_row.append(self._fetch_btn)
        catalog_vbox.append(reg_row)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self._catalog_listbox = Gtk.ListBox()
        self._catalog_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._catalog_listbox.add_css_class("boxed-list")
        scrolled.set_child(self._catalog_listbox)
        catalog_vbox.append(scrolled)

        catalog_frame.set_child(catalog_vbox)
        box.append(catalog_frame)
        self._populate_catalog_placeholder(
            "Click 'Fetch Catalog' to browse add-ons from the registry URL."
        )
        return box

    def _clear_listbox(self, listbox: Gtk.ListBox) -> None:
        while True:
            row = listbox.get_row_at_index(0)
            if row is None:
                break
            listbox.remove(row)

    def _disabled_set(self) -> set[str]:
        raw = getattr(self._config, "DISABLED_PLUGINS", []) or []
        return {str(item) for item in raw}

    def _save_config_key(self, key: str, value: object) -> None:
        setattr(self._config, key, value)
        try:
            data = app_config.load_config()
            data[key] = value
            app_config.save_config(data)
        except OSError as exc:
            self._set_status(f"Could not save settings: {exc}")

    def _set_status(self, message: str, *, is_error: bool = False) -> None:
        self._status_bar.set_text(message)
        if is_error:
            self._status_bar.remove_css_class("dim-label")
            self._status_bar.add_css_class("error")
        else:
            self._status_bar.remove_css_class("error")
            self._status_bar.add_css_class("dim-label")

    def _show_restart_banner(self, message: str | None = None) -> None:
        if message:
            self._banner_label.set_text(message)
        self._banner.set_visible(True)

    def _apply_live_reload(self, action_summary: str) -> None:
        """Reload plugins live when supported, falling back to a restart banner."""
        if self._on_plugins_changed is None:
            self._show_restart_banner(f"{action_summary} Restart EstiSketch to apply changes.")
            return
        try:
            self._on_plugins_changed()
        except Exception as exc:
            self._set_status(f"{action_summary} Live reload error: {exc}", is_error=True)
            self._show_restart_banner(
                f"{action_summary} Live reload hit an error ({exc}); restart EstiSketch."
            )
            return
        self._banner.set_visible(False)
        load_errors = (
            self._plugin_manager.load_errors
            if self._plugin_manager is not None
            else []
        )
        if load_errors:
            first_err = load_errors[0].error
            extra = (
                f" (+{len(load_errors) - 1} more)"
                if len(load_errors) > 1
                else ""
            )
            self._set_status(
                f"{action_summary} Failed to load add-on: {first_err}{extra}",
                is_error=True,
            )
            return
        upgrade_needed = (
            self._plugin_manager.host_upgrade_required
            if self._plugin_manager is not None
            else []
        )
        if upgrade_needed:
            first = upgrade_needed[0]
            self._set_status(
                f"{action_summary} Update EstiSketch to v{first.requires_host_version} "
                f"or newer to use '{first.name}'.",
                is_error=False,
            )
            if not os.environ.get("PYTEST_CURRENT_TEST") and first.requires_host_version:
                present_host_upgrade_dialog(
                    self,
                    first.name or first.plugin_id,
                    first.requires_host_version,
                )
            return
        self._set_status(f"{action_summary} Applied immediately — no restart required.")

    def _on_reload_all_clicked(self, _button: Gtk.Button) -> None:
        self._apply_live_reload("Add-ons reloaded.")
        self.refresh_installed_list()

    def _collect_display_rows(self) -> list[_DisplayAddonRow]:
        disabled = self._disabled_set()
        rows: list[_DisplayAddonRow] = []
        seen_paths: set[str] = set()
        seen_ids: set[str] = set()

        runtime_records: list[PluginRecord] = (
            self._plugin_manager.get_records()
            if self._plugin_manager is not None
            else []
        )
        for rec in runtime_records:
            if rec.source == "user" and rec.install_path is not None:
                if not rec.install_path.exists():
                    continue
                seen_paths.add(os.path.normcase(str(rec.install_path.resolve())))
            seen_ids.add(rec.plugin_id)
            is_enabled = rec.plugin_id not in disabled
            if not is_enabled:
                status = "Disabled"
            elif rec.requires_host_version:
                status = "Update Required"
            elif rec.loaded:
                status = "Active"
            elif rec.error:
                status = "Error"
            else:
                status = "Restart required"
            rows.append(
                _DisplayAddonRow(
                    addon_id=rec.plugin_id,
                    name=rec.name,
                    version=rec.version,
                    description=rec.description,
                    source=rec.source,
                    install_path=rec.install_path,
                    enabled=is_enabled,
                    status_label=status,
                    error=rec.error,
                    requires_host_version=rec.requires_host_version,
                )
            )

        for manifest in discover_installed_manifests(plugins_dir=self._plugins_dir):
            resolved = os.path.normcase(str(manifest.install_path.resolve()))
            if resolved in seen_paths:
                continue
            is_enabled = manifest.addon_id not in disabled
            req_ver = check_host_version_compatibility(manifest.min_estisketch_version)
            if not is_enabled:
                pending_status = "Disabled"
            elif req_ver:
                pending_status = "Update Required"
            else:
                pending_status = "Pending (Restart required)"
            rows.append(
                _DisplayAddonRow(
                    addon_id=manifest.addon_id,
                    name=manifest.name,
                    version=manifest.version,
                    description=manifest.description,
                    source="user",
                    install_path=manifest.install_path,
                    enabled=is_enabled,
                    status_label=pending_status,
                    error=None,
                    requires_host_version=req_ver if is_enabled else None,
                )
            )

        return rows

    def refresh_installed_list(self) -> None:
        """Rebuild the Installed Add-ons list from runtime state and user plugins dir."""
        self._clear_listbox(self._installed_listbox)
        rows = self._collect_display_rows()
        if not rows:
            empty = Gtk.Label(
                label=(
                    "No add-ons installed yet. Install from a local folder/archive "
                    "or switch to 'Browse & Install'."
                )
            )
            empty.set_margin_top(20)
            empty.set_margin_bottom(20)
            empty.set_wrap(True)
            empty.add_css_class("dim-label")
            self._installed_listbox.append(empty)
            return

        for item in rows:
            self._installed_listbox.append(self._make_installed_row_widget(item))

    def _make_installed_row_widget(self, item: _DisplayAddonRow) -> Gtk.Widget:
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row_box.set_margin_top(8)
        row_box.set_margin_bottom(8)
        row_box.set_margin_start(10)
        row_box.set_margin_end(10)

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info_box.set_hexpand(True)

        title_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        title = item.name or item.addon_id
        if item.version:
            title = f"{title} v{item.version}"
        title_lbl = Gtk.Label(label=title)
        title_lbl.set_xalign(0.0)
        title_lbl.set_markup(f"<b>{GLib.markup_escape_text(title)}</b>")
        title_row.append(title_lbl)

        src_lbl = Gtk.Label(
            label="User Add-on" if item.source == "user" else "System Package"
        )
        src_lbl.add_css_class("dim-label")
        title_row.append(src_lbl)

        status_lbl = Gtk.Label(label=f"[{item.status_label}]")
        if item.error:
            status_lbl.add_css_class("error")
        elif item.status_label == "Update Required":
            status_lbl.add_css_class("warning")
        elif item.status_label == "Active":
            status_lbl.add_css_class("success")
        else:
            status_lbl.add_css_class("dim-label")
        title_row.append(status_lbl)
        info_box.append(title_row)

        if item.description:
            desc_lbl = Gtk.Label(label=item.description)
            desc_lbl.set_xalign(0.0)
            desc_lbl.set_wrap(True)
            desc_lbl.add_css_class("dim-label")
            info_box.append(desc_lbl)

        if item.error:
            err_lbl = Gtk.Label(label=f"Error: {item.error}")
            err_lbl.set_xalign(0.0)
            err_lbl.set_wrap(True)
            err_lbl.add_css_class("error")
            info_box.append(err_lbl)
        elif item.requires_host_version:
            req_lbl = Gtk.Label(
                label=(
                    f"Requires EstiSketch v{item.requires_host_version} or newer "
                    f"(installed: v{__version__}). Updating EstiSketch is free."
                )
            )
            req_lbl.set_xalign(0.0)
            req_lbl.set_wrap(True)
            req_lbl.add_css_class("dim-label")
            info_box.append(req_lbl)

        row_box.append(info_box)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        controls.set_valign(Gtk.Align.CENTER)

        if item.requires_host_version and not item.error:
            update_btn = Gtk.Button(label="Update EstiSketch")
            update_btn.add_css_class("suggested-action")
            update_btn.connect(
                "clicked",
                lambda _b: open_external_url(DOWNLOAD_PAGE_URL, self),
            )
            controls.append(update_btn)

        switch = Gtk.Switch()
        switch.set_active(item.enabled)
        switch.set_valign(Gtk.Align.CENTER)
        switch.set_tooltip_text("Enable or disable this add-on on startup")
        switch.connect(
            "state-set",
            lambda _sw, active, aid=item.addon_id: self._on_toggle_addon(aid, active),
        )
        controls.append(switch)

        remove_btn = Gtk.Button(label="Uninstall")
        if item.source == "user" and item.install_path is not None:
            remove_btn.add_css_class("destructive-action")
            remove_btn.connect(
                "clicked",
                lambda _b, row=item: self._confirm_uninstall(row),
            )
        else:
            remove_btn.set_sensitive(False)
            remove_btn.set_tooltip_text(
                "Installed via system Python environment; manage with pip/conda."
            )
        controls.append(remove_btn)
        row_box.append(controls)
        return row_box

    def _on_toggle_addon(self, addon_id: str, enabled: bool) -> bool:
        disabled = self._disabled_set()
        if enabled:
            disabled.discard(addon_id)
        else:
            disabled.add(addon_id)
        self._save_config_key("DISABLED_PLUGINS", sorted(disabled))
        state_word = "enabled" if enabled else "disabled"
        self._apply_live_reload(f"Add-on '{addon_id}' {state_word}.")
        GLib.idle_add(lambda: (self.refresh_installed_list(), False)[1])
        return False

    def _confirm_uninstall(self, item: _DisplayAddonRow) -> None:
        if item.install_path is None:
            return
        alert = Gtk.AlertDialog()
        alert.set_message(f"Uninstall '{item.name or item.addon_id}'?")
        if item.install_path.is_symlink():
            detail = (
                f"This removes the symlink '{item.install_path}' from your user "
                "plugins directory (the linked target folder will be preserved)."
            )
        else:
            detail = (
                f"This removes '{item.install_path}' from your user plugins directory."
            )
        alert.set_detail(detail)
        alert.set_buttons(["Cancel", "Uninstall"])
        alert.set_cancel_button(0)
        alert.set_default_button(0)
        alert.choose(
            self,
            None,
            lambda dlg, res, row=item: self._on_uninstall_confirmed(dlg, res, row),
        )

    def _on_uninstall_confirmed(
        self,
        dialog: Gtk.AlertDialog,
        result: Gio.AsyncResult,
        item: _DisplayAddonRow,
    ) -> None:
        try:
            choice = dialog.choose_finish(result)
        except GLib.Error:
            return
        if choice != 1 or item.install_path is None:
            return
        try:
            uninstall_addon(item.install_path, plugins_dir=self._plugins_dir)
        except (OSError, ValueError) as exc:
            self._set_status(f"Uninstall failed: {exc}")
            return
        disabled = self._disabled_set()
        if item.addon_id in disabled:
            disabled.discard(item.addon_id)
            self._save_config_key("DISABLED_PLUGINS", sorted(disabled))
        self._apply_live_reload(f"Uninstalled '{item.name or item.addon_id}'.")
        self.refresh_installed_list()

    def _on_visit_website_clicked(self, _button: Gtk.Button) -> None:
        if callable(self._on_open_website):
            self._on_open_website()
            return
        if not open_external_url(WEBSITE_URL, self):
            self._set_status(f"Visit {WEBSITE_URL} in your browser.")

    def _on_open_plugins_folder(self, _button: Gtk.Button) -> None:
        self._plugins_dir.mkdir(parents=True, exist_ok=True)
        gfile = Gio.File.new_for_path(str(self._plugins_dir))
        if hasattr(Gtk, "FileLauncher"):
            launcher = Gtk.FileLauncher.new(gfile)
            launcher.launch(self, None, None)
        else:
            self._set_status(f"Plugins directory: {self._plugins_dir}")

    def _on_install_folder_clicked(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Add-on Folder")
        retain_file_dialog(dialog)
        dialog.select_folder(self, None, self._on_folder_selected)

    def _restore_parent_focus(self) -> bool:
        """Restore focus to the parent window after closing on Win32/GTK4."""
        if self._parent_window is not None and self._parent_window.get_visible():
            self._parent_window.present()
        return False

    def _on_close_request(self, _window: Gtk.Window) -> bool:
        """Clear modality and transient parenting cleanly before Win32 window teardown."""
        self.set_modal(False)
        self.set_transient_for(None)
        if self._parent_window is not None:
            GLib.idle_add(self._restore_parent_focus)
        return False

    def _on_folder_selected(
        self,
        dialog: Gtk.FileDialog,
        result: Gio.AsyncResult,
    ) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return
        finally:
            release_file_dialog(dialog)
        path_str = folder.get_path() if folder is not None else None
        if path_str:
            GLib.idle_add(self._run_deferred_local_install, Path(path_str))

    def _on_install_file_clicked(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Select Add-on Archive (.zip, .whl, .tar.gz) or .py")
        flt = Gtk.FileFilter()
        flt.set_name("EstiSketch Add-ons (*.zip, *.whl, *.tar.gz, *.tgz, *.py)")
        for pattern in ("*.zip", "*.whl", "*.tar.gz", "*.tgz", "*.py"):
            flt.add_pattern(pattern)
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(flt)
        dialog.set_filters(filters)
        dialog.set_default_filter(flt)
        retain_file_dialog(dialog)
        dialog.open(self, None, self._on_file_selected)

    def _on_file_selected(
        self,
        dialog: Gtk.FileDialog,
        result: Gio.AsyncResult,
    ) -> None:
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        finally:
            release_file_dialog(dialog)
        path_str = gfile.get_path() if gfile is not None else None
        if path_str:
            GLib.idle_add(self._run_deferred_local_install, Path(path_str))

    def _run_deferred_local_install(self, src_path: Path) -> bool:
        """Install selected add-on after the native file chooser closes cleanly."""
        self._install_local_and_refresh(src_path)
        return False

    def _install_local_and_refresh(self, src_path: Path) -> None:
        try:
            res = install_from_local_path(src_path, plugins_dir=self._plugins_dir)
        except Exception as exc:
            self._set_status(f"Install failed: {exc}", is_error=True)
            return
        self._handle_install_result(res)

    def _handle_install_result(self, res: InstallResult) -> None:
        self._apply_live_reload(f"Installed '{res.name}'.")
        self.refresh_installed_list()
        self._stack.set_visible_child_name("installed")

    def _populate_catalog_placeholder(self, text: str) -> None:
        self._clear_listbox(self._catalog_listbox)
        lbl = Gtk.Label(label=text)
        lbl.set_margin_top(20)
        lbl.set_margin_bottom(20)
        lbl.set_wrap(True)
        lbl.add_css_class("dim-label")
        self._catalog_listbox.append(lbl)

    def _on_fetch_catalog_clicked(self, _button: Gtk.Button) -> None:
        url = self._registry_entry.get_text().strip()
        if not url:
            self._set_status("Enter an add-on registry JSON URL first.")
            return
        self._save_config_key("ADDON_REGISTRY_URL", url)
        self._fetch_btn.set_sensitive(False)
        self._set_status(f"Fetching add-on catalog from {url}...")

        def worker() -> None:
            try:
                entries = fetch_addon_catalog(url)
                GLib.idle_add(self._on_catalog_fetched, entries, None)
            except Exception as exc:
                GLib.idle_add(self._on_catalog_fetched, [], str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_catalog_fetched(
        self,
        entries: list[CatalogAddonEntry],
        error_msg: str | None,
    ) -> bool:
        self._fetch_btn.set_sensitive(True)
        if error_msg is not None:
            self._populate_catalog_placeholder(f"Could not fetch catalog: {error_msg}")
            self._set_status(f"Catalog fetch failed: {error_msg}")
            return False
        self._catalog_entries = list(entries)
        self._clear_listbox(self._catalog_listbox)
        if not entries:
            self._populate_catalog_placeholder("Catalog contains no add-ons.")
            self._set_status("Catalog loaded (0 add-ons).")
            return False
        for entry in entries:
            self._catalog_listbox.append(self._make_catalog_row_widget(entry))
        self._set_status(f"Loaded {len(entries)} catalog add-on(s).")
        return False

    def _make_catalog_row_widget(self, entry: CatalogAddonEntry) -> Gtk.Widget:
        row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row_box.set_margin_top(8)
        row_box.set_margin_bottom(8)
        row_box.set_margin_start(10)
        row_box.set_margin_end(10)

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        info_box.set_hexpand(True)

        header = f"{entry.name} v{entry.version}" if entry.version else entry.name
        title_lbl = Gtk.Label()
        title_lbl.set_xalign(0.0)
        title_lbl.set_markup(f"<b>{GLib.markup_escape_text(header)}</b>")
        info_box.append(title_lbl)

        if entry.author:
            author_lbl = Gtk.Label(label=f"Author: {entry.author}")
            author_lbl.set_xalign(0.0)
            author_lbl.add_css_class("dim-label")
            info_box.append(author_lbl)

        if entry.description:
            desc_lbl = Gtk.Label(label=entry.description)
            desc_lbl.set_xalign(0.0)
            desc_lbl.set_wrap(True)
            desc_lbl.add_css_class("dim-label")
            info_box.append(desc_lbl)

        row_box.append(info_box)

        install_btn = Gtk.Button(label="Install")
        install_btn.add_css_class("suggested-action")
        install_btn.set_valign(Gtk.Align.CENTER)
        install_btn.connect(
            "clicked",
            lambda btn, url=entry.download_url, digest=entry.sha256: self._start_url_install(
                url, trigger_btn=btn, expected_sha256=digest
            ),
        )
        row_box.append(install_btn)
        return row_box

    def _on_install_direct_url_clicked(self, _button: Gtk.Button) -> None:
        url = self._direct_url_entry.get_text().strip()
        if not url:
            self._set_status("Enter an http:// or https:// add-on download URL.")
            return
        self._start_url_install(url, trigger_btn=self._direct_url_btn)

    def _start_url_install(
        self,
        url: str,
        *,
        trigger_btn: Gtk.Button,
        expected_sha256: str = "",
    ) -> None:
        trigger_btn.set_sensitive(False)
        self._set_status(f"Downloading add-on from {url}...")

        def worker() -> None:
            try:
                res = install_from_url(
                    url,
                    plugins_dir=self._plugins_dir,
                    expected_sha256=expected_sha256,
                )
                GLib.idle_add(self._on_url_install_finished, trigger_btn, res, None)
            except Exception as exc:
                GLib.idle_add(self._on_url_install_finished, trigger_btn, None, str(exc))

        threading.Thread(target=worker, daemon=True).start()

    def _on_url_install_finished(
        self,
        trigger_btn: Gtk.Button,
        res: InstallResult | None,
        error_msg: str | None,
    ) -> bool:
        trigger_btn.set_sensitive(True)
        if error_msg is not None or res is None:
            self._set_status(
                f"Download/install failed: {error_msg or 'unknown error'}",
                is_error=True,
            )
            return False
        self._handle_install_result(res)
        return False
