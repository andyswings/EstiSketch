"""GTK4 Fixture Browser and Kitchen/Bath Vanity Layout Generator dialogs."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango  # noqa: E402

from ..Canvas.render_fixtures import draw_fixture_list, draw_fixture_preview_icon  # noqa: E402
from ..config import load_config, save_config  # noqa: E402
from ..fixtures_catalog import (  # noqa: E402
    COUNTERTOP_MATERIALS,
    FIXTURE_CATALOG,
    FIXTURE_CATEGORIES,
    LAYOUT_PRESETS,
    generate_kitchen_or_vanity_layout,
)
from ..measurement_utils import format_metric, is_metric  # noqa: E402
from ._tab_memory import bind_stack_tab_memory  # noqa: E402
from .unit_widgets import LengthSpinAdapter  # noqa: E402


def _load_fixture_pref_list(key: str) -> list[str]:
    """Read a string list preference from EstiSketch user config."""
    try:
        cfg = load_config()
    except OSError:
        return []
    raw = cfg.get(key)
    if not isinstance(raw, list):
        return []
    return [str(x) for x in raw if isinstance(x, str) and x]


def _save_fixture_pref_list(key: str, items: list[str]) -> None:
    """Persist a string list preference in EstiSketch user config."""
    try:
        cfg = load_config()
        cfg[key] = list(items)
        save_config(cfg)
    except OSError:
        pass


class FixtureBrowserDialog(Gtk.Window):
    """Searchable 3D/2D symbol catalog for selecting, favoriting, and placing a Fixture."""

    def __init__(self, parent, canvas, on_selected=None):
        super().__init__(
            title="Cabinet, Fixture, Furniture & 3D Asset Library",
            transient_for=parent,
        )
        self.set_default_size(760, 620)
        self.canvas = canvas
        self.on_selected = on_selected
        self.selected_symbol = (
            getattr(canvas, "active_fixture_type", "base_cabinet") or "base_cabinet"
        )
        self._favorites: list[str] = _load_fixture_pref_list("FAVORITE_FIXTURES")
        self._recents: list[str] = _load_fixture_pref_list("RECENT_FIXTURES")
        self._view_mode: str = "grid"
        self._preview_mode: str = "3d"
        self._populating: bool = False
        self._row_symbols: dict[Gtk.ListBoxRow, str] = {}
        self._card_symbols: dict[Gtk.FlowBoxChild, str] = {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.set_margin_top(10)
        root.set_margin_bottom(10)
        root.set_margin_start(10)
        root.set_margin_end(10)
        self.set_child(root)

        # Row 1: Search + Category + Source Filter
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(
            "Search name, tag, material, or dimension (e.g., 36\", walnut, sofa)..."
        )
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("search-changed", lambda _e: self._populate_list())
        filter_row.append(self.search_entry)

        self.cat_combo = Gtk.ComboBoxText()
        self.cat_combo.append("all", "All Categories")
        for key, label in FIXTURE_CATEGORIES:
            self.cat_combo.append(key, label)
        self.cat_combo.set_active_id("all")
        self.cat_combo.connect("changed", lambda _c: self._populate_list())
        filter_row.append(self.cat_combo)

        self.source_combo = Gtk.ComboBoxText()
        self.source_combo.append("all", "All Sources")
        self.source_combo.append("favorites", "★ Favorites")
        self.source_combo.append("bundled", "Built-in Library")
        self.source_combo.append("pack", "Asset Packs")
        self.source_combo.append("user", "User Imports")
        self.source_combo.set_active_id("all")
        self._syncing_source_filter = False
        self.source_combo.connect("changed", self._on_source_combo_changed)
        filter_row.append(self.source_combo)

        self.favorites_only_btn = Gtk.ToggleButton(label="★ Favorites")
        self.favorites_only_btn.set_tooltip_text("Show only favorited fixtures and assets")
        self.favorites_only_btn.connect("toggled", self._on_favorites_only_toggled)
        filter_row.append(self.favorites_only_btn)
        root.append(filter_row)

        # Row 2: View controls (Grid/List, 3D/2D Thumbnails, Import OBJ/3D)
        toolbar_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        view_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        view_group.add_css_class("linked")
        self.grid_view_btn = Gtk.ToggleButton(label="Grid")
        self.list_view_btn = Gtk.ToggleButton(label="List")
        self.list_view_btn.set_group(self.grid_view_btn)
        self.grid_view_btn.set_active(True)
        self.grid_view_btn.connect("toggled", self._on_view_mode_toggled)
        view_group.append(self.grid_view_btn)
        view_group.append(self.list_view_btn)
        toolbar_row.append(view_group)

        prev_group = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        prev_group.add_css_class("linked")
        self.prev_3d_btn = Gtk.ToggleButton(label="3D Preview")
        self.prev_2d_btn = Gtk.ToggleButton(label="2D Symbol")
        self.prev_2d_btn.set_group(self.prev_3d_btn)
        self.prev_3d_btn.set_active(True)
        self.prev_3d_btn.connect("toggled", self._on_preview_mode_toggled)
        prev_group.append(self.prev_3d_btn)
        prev_group.append(self.prev_2d_btn)
        toolbar_row.append(prev_group)

        self.count_lbl = Gtk.Label(label="", xalign=0.0)
        self.count_lbl.add_css_class("dim-label")
        self.count_lbl.set_hexpand(True)
        toolbar_row.append(self.count_lbl)

        self.packs_btn = Gtk.Button(label="Asset Packs...")
        self.packs_btn.set_tooltip_text(
            "Install, enable, disable, or remove .esk-pack 3D asset packs"
        )
        self.packs_btn.connect("clicked", self._on_manage_packs_clicked)
        toolbar_row.append(self.packs_btn)

        self.import_btn = Gtk.Button(label="Import OBJ / 3D...")
        self.import_btn.set_tooltip_text(
            "Open the 4-step wizard to import a .glb, .gltf, or .obj model"
        )
        self.import_btn.connect("clicked", self._on_import_clicked)
        toolbar_row.append(self.import_btn)
        root.append(toolbar_row)

        # Recently used bar
        self.recent_frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        recent_lbl = Gtk.Label(label="Recent:", xalign=0.0)
        recent_lbl.add_css_class("dim-label")
        self.recent_frame.append(recent_lbl)
        recent_scroll = Gtk.ScrolledWindow()
        recent_scroll.set_hexpand(True)
        recent_scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.NEVER)
        self.recent_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        recent_scroll.set_child(self.recent_box)
        self.recent_frame.append(recent_scroll)
        root.append(self.recent_frame)

        # Main catalog stack: Grid (FlowBox) | List (ListBox)
        self.view_stack = Gtk.Stack()
        self.view_stack.set_vexpand(True)

        grid_scroll = Gtk.ScrolledWindow()
        grid_scroll.set_vexpand(True)
        grid_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.flowbox = Gtk.FlowBox()
        self.flowbox.set_valign(Gtk.Align.START)
        self.flowbox.set_max_children_per_line(6)
        self.flowbox.set_min_children_per_line(2)
        self.flowbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.flowbox.set_column_spacing(8)
        self.flowbox.set_row_spacing(8)
        self.flowbox.connect("selected-children-changed", self._on_card_selected)
        self.flowbox.connect("child-activated", self._on_card_activated)
        grid_scroll.set_child(self.flowbox)
        self.view_stack.add_named(grid_scroll, "grid")

        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_vexpand(True)
        list_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-selected", self._on_row_selected)
        self.listbox.connect("row-activated", self._on_row_activated)
        list_scroll.set_child(self.listbox)
        self.view_stack.add_named(list_scroll, "list")

        self.view_stack.set_visible_child_name("grid")
        restored_view = bind_stack_tab_memory(self.view_stack, "estisketch.fixture_browser")
        if restored_view == "list":
            self._view_mode = "list"
            self.list_view_btn.set_active(True)
        root.append(self.view_stack)

        # Action footer
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.status_lbl = Gtk.Label(
            label="Click any symbol, then click canvas to place (R to rotate, F for library)",
            xalign=0,
        )
        self.status_lbl.add_css_class("dim-label")
        self.status_lbl.set_hexpand(True)
        footer.append(self.status_lbl)

        self.keep_open_check = Gtk.CheckButton(label="Keep open")
        self.keep_open_check.set_active(True)
        self.keep_open_check.set_tooltip_text(
            "Keep the Fixture Library open so you can switch symbols without reopening it"
        )
        footer.append(self.keep_open_check)

        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        footer.append(close_btn)

        self.place_btn = Gtk.Button(label="Select & Place")
        self.place_btn.add_css_class("suggested-action")
        self.place_btn.connect(
            "clicked",
            lambda _b: self._commit_selection(close_after=not self.keep_open_check.get_active()),
        )
        footer.append(self.place_btn)
        root.append(footer)

        self._rebuild_recents_bar()
        self._populate_list()

    def _make_preview_widget(self, sym: str, spec: dict, size: int) -> Gtk.Widget:
        """Return either a 3D PNG thumbnail Picture or a 2D Cairo symbol DrawingArea."""
        thumb_path = str(spec.get("thumbnail_path") or "")
        if self._preview_mode == "3d" and thumb_path and Path(thumb_path).is_file():
            pic = Gtk.Picture.new_for_filename(thumb_path)
            pic.set_size_request(size, size)
            pic.set_can_shrink(True)
            return pic
        thumb = Gtk.DrawingArea()
        thumb.set_content_width(size)
        thumb.set_content_height(size)
        thumb.set_draw_func(
            lambda _da, cr, w, h, s=sym: draw_fixture_preview_icon(cr, s, w, h)
        )
        return thumb

    def _make_fav_button(self, sym: str) -> Gtk.Button:
        """Create a compact Favorite toggle button for a fixture symbol."""
        is_fav = sym in self._favorites
        btn = Gtk.Button(label="★" if is_fav else "☆")
        btn.add_css_class("flat")
        btn.set_tooltip_text("Toggle favorite")
        btn.connect("clicked", lambda _b, s=sym: self._toggle_favorite(s))
        return btn

    def _on_source_combo_changed(self, _combo: Gtk.ComboBoxText) -> None:
        if getattr(self, "_syncing_source_filter", False):
            return
        self._syncing_source_filter = True
        try:
            is_fav = (self.source_combo.get_active_id() or "all") == "favorites"
            if self.favorites_only_btn.get_active() != is_fav:
                self.favorites_only_btn.set_active(is_fav)
        finally:
            self._syncing_source_filter = False
        self._populate_list()

    def _on_favorites_only_toggled(self, btn: Gtk.ToggleButton) -> None:
        if getattr(self, "_syncing_source_filter", False):
            return
        self._syncing_source_filter = True
        try:
            target = "favorites" if btn.get_active() else "all"
            if (self.source_combo.get_active_id() or "all") != target:
                self.source_combo.set_active_id(target)
        finally:
            self._syncing_source_filter = False
        self._populate_list()

    def _toggle_favorite(self, sym: str) -> None:
        if sym in self._favorites:
            self._favorites = [s for s in self._favorites if s != sym]
        else:
            self._favorites = [sym] + [s for s in self._favorites if s != sym]
        _save_fixture_pref_list("FAVORITE_FIXTURES", self._favorites)
        cfg = getattr(self.canvas, "config", None) if self.canvas is not None else None
        if cfg is not None:
            setattr(cfg, "FAVORITE_FIXTURES", list(self._favorites))
        self._populate_list()

    def _record_recent(self, sym: str) -> None:
        if not sym or sym not in FIXTURE_CATALOG:
            return
        self._recents = [sym] + [s for s in self._recents if s != sym]
        self._recents = self._recents[:10]
        _save_fixture_pref_list("RECENT_FIXTURES", self._recents)
        self._rebuild_recents_bar()

    def _rebuild_recents_bar(self) -> None:
        while True:
            ch = self.recent_box.get_first_child()
            if ch is None:
                break
            self.recent_box.remove(ch)
        valid = [s for s in self._recents if s in FIXTURE_CATALOG]
        self.recent_frame.set_visible(bool(valid))
        for sym in valid[:8]:
            spec = FIXTURE_CATALOG[sym]
            btn = Gtk.Button(label=spec["label"])
            btn.add_css_class("flat")
            btn.connect("clicked", lambda _b, s=sym: self._select_recent(s))
            self.recent_box.append(btn)

    def _select_recent(self, sym: str) -> None:
        self.selected_symbol = sym
        self._commit_selection(close_after=not self.keep_open_check.get_active())

    def _on_view_mode_toggled(self, _btn: Gtk.ToggleButton) -> None:
        self._view_mode = "grid" if self.grid_view_btn.get_active() else "list"
        self.view_stack.set_visible_child_name(self._view_mode)

    def _on_preview_mode_toggled(self, _btn: Gtk.ToggleButton) -> None:
        self._preview_mode = "3d" if self.prev_3d_btn.get_active() else "2d"
        self._populate_list()

    def _on_import_clicked(self, _btn: Gtk.Button) -> None:
        from .asset_import_wizard import AssetImportWizard

        dlg = AssetImportWizard(
            self,
            canvas=self.canvas,
            on_imported=self._on_asset_imported,
        )
        dlg.present()

    def _on_manage_packs_clicked(self, _btn: Gtk.Button) -> None:
        from .asset_pack_manager import AssetPackManagerDialog

        cfg_ns = getattr(self.canvas, "config", None) if self.canvas is not None else None
        dlg = AssetPackManagerDialog(
            self,
            config_ns=cfg_ns,
            on_packs_changed=self._on_packs_changed,
        )
        dlg.present()

    def _on_packs_changed(self) -> None:
        self._populate_list()
        if self.canvas is not None:
            dock = getattr(self.canvas, "properties_dock", None)
            if dock is not None and hasattr(dock, "fixture_page"):
                if hasattr(dock.fixture_page, "refresh_catalog_choices"):
                    dock.fixture_page.refresh_catalog_choices()
            vp = getattr(self.canvas, "viewport_3d", None)
            if vp is not None:
                if hasattr(vp, "register_user_asset_roots"):
                    vp.register_user_asset_roots(force=True)
                if hasattr(vp, "mark_dirty"):
                    vp.mark_dirty()

    def _on_asset_imported(self, symbol_type: str) -> None:
        self.selected_symbol = symbol_type
        self.source_combo.set_active_id("all")
        self.cat_combo.set_active_id("all")
        self._populate_list()
        if self.canvas is not None:
            dock = getattr(self.canvas, "properties_dock", None)
            if dock is not None and hasattr(dock, "fixture_page"):
                if hasattr(dock.fixture_page, "refresh_catalog_choices"):
                    dock.fixture_page.refresh_catalog_choices()

    def _filtered_items(self) -> list[tuple[str, dict]]:
        query = self.search_entry.get_text().strip().lower()
        cat_filter = self.cat_combo.get_active_id() or "all"
        src_filter = self.source_combo.get_active_id() or "all"
        cat_labels = dict(FIXTURE_CATEGORIES)
        fav_set = set(self._favorites)
        matches: list[tuple[str, dict]] = []

        for sym, spec in FIXTURE_CATALOG.items():
            if cat_filter != "all" and spec["category"] != cat_filter:
                continue
            src_type = str(spec.get("source_type") or "bundled")
            if src_filter == "favorites" and sym not in fav_set:
                continue
            if src_filter == "user" and src_type != "user":
                continue
            if src_filter == "pack" and src_type != "pack":
                continue
            if src_filter == "bundled" and src_type != "bundled":
                continue

            cat_label = cat_labels.get(spec["category"], "")
            tags_str = " ".join(str(t) for t in (spec.get("tags") or []))
            dims_str = f"{spec['width']:g}\" {spec['depth']:g}\" {spec['height']:.1f}\""
            hay = f"{sym} {spec['label']} {spec['short_tag']} {cat_label} {tags_str} {dims_str}"
            if query and query not in hay.lower():
                continue
            matches.append((sym, spec))
        return matches

    def _populate_list(self) -> None:
        self._populating = True
        try:
            while True:
                ch = self.listbox.get_first_child()
                if ch is None:
                    break
                self.listbox.remove(ch)
            while True:
                ch = self.flowbox.get_first_child()
                if ch is None:
                    break
                self.flowbox.remove(ch)
            self._row_symbols.clear()
            self._card_symbols.clear()

            items = self._filtered_items()
            self.count_lbl.set_label(f"{len(items)} items")

            for sym, spec in items:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                card.set_size_request(142, 162)
                card.set_margin_top(6)
                card.set_margin_bottom(6)
                card.set_margin_start(6)
                card.set_margin_end(6)

                top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
                spacer = Gtk.Box()
                spacer.set_hexpand(True)
                top_row.append(spacer)
                if spec.get("source_type") == "user":
                    badge = Gtk.Label(label="OBJ")
                    badge.add_css_class("dim-label")
                    top_row.append(badge)
                elif spec.get("source_type") == "pack":
                    badge = Gtk.Label(label="PACK")
                    badge.add_css_class("dim-label")
                    top_row.append(badge)
                top_row.append(self._make_fav_button(sym))
                card.append(top_row)

                prev_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
                prev_wrap.set_halign(Gtk.Align.CENTER)
                prev_wrap.append(self._make_preview_widget(sym, spec, 88))
                card.append(prev_wrap)

                title = Gtk.Label(label=spec["label"], xalign=0.5)
                title.set_max_width_chars(18)
                title.set_ellipsize(Pango.EllipsizeMode.END)
                card.append(title)

                if is_metric():
                    dims = (
                        f"{format_metric(spec['width'])}×"
                        f"{format_metric(spec['depth'])}×"
                        f"{format_metric(spec['height'])}"
                    )
                else:
                    dims = (
                        f"{spec['width']:g}\"×{spec['depth']:g}\"×"
                        f"{spec['height']:.0f}\""
                    )
                sub = Gtk.Label(label=dims, xalign=0.5)
                sub.add_css_class("dim-label")
                card.append(sub)

                fb_child = Gtk.FlowBoxChild()
                fb_child.set_child(card)
                self._card_symbols[fb_child] = sym
                self.flowbox.append(fb_child)
                if sym == self.selected_symbol:
                    self.flowbox.select_child(fb_child)

                row = Gtk.ListBoxRow()
                hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                hbox.set_margin_top(4)
                hbox.set_margin_bottom(4)
                hbox.set_margin_start(6)
                hbox.set_margin_end(6)

                hbox.append(self._make_preview_widget(sym, spec, 52))

                vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                vbox.set_hexpand(True)
                row_title = Gtk.Label(label=spec["label"], xalign=0)
                row_title.add_css_class("heading")
                vbox.append(row_title)

                if is_metric():
                    row_dims = (
                        f"{format_metric(spec['width'])}W × "
                        f"{format_metric(spec['depth'])}D × "
                        f"{format_metric(spec['height'])}H"
                    )
                    if spec["elevation"] > 0:
                        row_dims += f"  |  Elev: {format_metric(spec['elevation'])}"
                else:
                    row_dims = (
                        f"{spec['width']:g}\"W × {spec['depth']:g}\"D × "
                        f"{spec['height']:.1f}\"H"
                    )
                    if spec["elevation"] > 0:
                        row_dims += f"  |  Elev: {spec['elevation']:.0f}\""
                if spec["has_countertop"]:
                    row_dims += "  |  Countertop"
                if spec.get("source_type") == "user":
                    row_dims += "  |  User Import"
                elif spec.get("source_type") == "pack":
                    row_dims += "  |  Asset Pack"
                row_sub = Gtk.Label(label=row_dims, xalign=0)
                row_sub.add_css_class("dim-label")
                vbox.append(row_sub)
                hbox.append(vbox)
                hbox.append(self._make_fav_button(sym))

                row.set_child(hbox)
                self._row_symbols[row] = sym
                self.listbox.append(row)
                if sym == self.selected_symbol:
                    self.listbox.select_row(row)
        finally:
            self._populating = False

    def select_category_and_symbol(
        self,
        category_id: str | None = None,
        symbol: str | None = None,
    ) -> None:
        """Select a category filter and highlight ``symbol`` in the browser list."""
        prev_populating = self._populating
        self._populating = True
        try:
            if category_id:
                self.cat_combo.set_active_id(category_id)
            if symbol:
                self.selected_symbol = symbol
        finally:
            self._populating = prev_populating
        self._populate_list()

    def _activate_selected_in_canvas(self) -> None:
        if not self._populating and self.canvas is not None:
            self.canvas.active_fixture_type = self.selected_symbol
            if hasattr(self.canvas, "set_tool_mode"):
                self.canvas.set_tool_mode("add_fixture")
            if hasattr(self.canvas, "queue_draw"):
                self.canvas.queue_draw()

    def _on_card_selected(self, flowbox: Gtk.FlowBox) -> None:
        selected = flowbox.get_selected_children()
        if not selected:
            return
        child = selected[0]
        if child in self._card_symbols:
            self.selected_symbol = self._card_symbols[child]
            self._activate_selected_in_canvas()

    def _on_card_activated(self, _flowbox: Gtk.FlowBox, child: Gtk.FlowBoxChild) -> None:
        if child in self._card_symbols:
            self.selected_symbol = self._card_symbols[child]
            self._commit_selection(close_after=not self.keep_open_check.get_active())

    def _on_row_selected(self, _listbox, row) -> None:
        if row is not None and row in self._row_symbols:
            self.selected_symbol = self._row_symbols[row]
            self._activate_selected_in_canvas()

    def _on_row_activated(self, _listbox, row) -> None:
        if row is not None and row in self._row_symbols:
            self.selected_symbol = self._row_symbols[row]
            self._commit_selection(close_after=not self.keep_open_check.get_active())

    def _commit_selection(self, close_after: bool = True) -> None:
        self._record_recent(self.selected_symbol)
        if self.canvas is not None:
            self.canvas.active_fixture_type = self.selected_symbol
            if hasattr(self.canvas, "set_tool_mode"):
                self.canvas.set_tool_mode("add_fixture")
            if hasattr(self.canvas, "queue_draw"):
                self.canvas.queue_draw()
        if callable(self.on_selected):
            self.on_selected(self.selected_symbol)
        if close_after:
            self.close()


class KitchenLayoutDialog(Gtk.Window):
    """Configuration dialog for parametric Kitchen and Bath Vanity layout presets."""

    def __init__(self, parent, canvas, on_configured=None, on_open_single_browser=None):
        super().__init__(title="Kitchen & Vanity Layout Generator", transient_for=parent)
        self.set_default_size(430, 560)
        self.canvas = canvas
        self.on_configured = on_configured
        self.on_open_single_browser = on_open_single_browser
        self._block_live_sync = True

        existing_cfg = getattr(canvas, "pending_layout_config", None) or {}

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(12)
        root.set_margin_end(12)
        self.set_child(root)

        def add_row(label_text, widget):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=label_text, xalign=0)
            lbl.set_hexpand(True)
            r.append(lbl)
            r.append(widget)
            root.append(r)
            return lbl

        self.preset_combo = Gtk.ComboBoxText()
        for key, label in LAYOUT_PRESETS:
            self.preset_combo.append(key, label)
        self.preset_combo.set_active_id(existing_cfg.get("layout_type", "l_shaped"))
        add_row("Layout Preset:", self.preset_combo)

        self.run_a_spin = Gtk.SpinButton.new_with_range(36, 360, 6)
        run_a_lbl = add_row("Primary Run Width (in):", self.run_a_spin)
        self._run_a_adapter = LengthSpinAdapter(
            self.run_a_spin,
            36.0,
            360.0,
            6.0,
            1,
            initial_in=float(existing_cfg.get("run_a", 120)),
            label=run_a_lbl,
            label_template="Primary Run Width ({unit}):",
        )

        self.run_b_spin = Gtk.SpinButton.new_with_range(36, 360, 6)
        run_b_lbl = add_row("Secondary Wing / Depth (in):", self.run_b_spin)
        self._run_b_adapter = LengthSpinAdapter(
            self.run_b_spin,
            36.0,
            360.0,
            6.0,
            1,
            initial_in=float(existing_cfg.get("run_b", 108)),
            label=run_b_lbl,
            label_template="Secondary Wing / Depth ({unit}):",
        )

        self.material_combo = Gtk.ComboBoxText()
        for mat in COUNTERTOP_MATERIALS:
            self.material_combo.append(mat, mat.replace("_", " ").title())
        self.material_combo.set_active_id(existing_cfg.get("countertop_material", "quartz"))
        add_row("Countertop Material:", self.material_combo)

        self.rot_combo = Gtk.ComboBoxText()
        for deg in ("0", "90", "180", "270"):
            self.rot_combo.append(deg, f"{deg}°")
        rot_init = str(int(round(float(existing_cfg.get("rotation_deg", 0)))) % 360)
        if rot_init not in ("0", "90", "180", "270"):
            rot_init = "0"
        self.rot_combo.set_active_id(rot_init)
        add_row("Orientation:", self.rot_combo)

        self.uppers_switch = Gtk.Switch()
        self.uppers_switch.set_active(bool(existing_cfg.get("include_uppers", True)))
        add_row("Include Upper Wall Cabinets:", self.uppers_switch)

        self.appliances_switch = Gtk.Switch()
        self.appliances_switch.set_active(bool(existing_cfg.get("include_appliances", True)))
        add_row("Include Appliances (Sink/Range/Ref):", self.appliances_switch)

        preview_frame = Gtk.Frame(label="Layout Preview")
        preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        preview_box.set_margin_top(6)
        preview_box.set_margin_bottom(6)
        preview_box.set_margin_start(6)
        preview_box.set_margin_end(6)
        self.preview_area = Gtk.DrawingArea()
        self.preview_area.set_content_height(170)
        self.preview_area.set_hexpand(True)
        self.preview_area.set_draw_func(self._draw_preview)
        preview_box.append(self.preview_area)
        self.preview_dims_label = Gtk.Label(label="", xalign=0.5)
        self.preview_dims_label.add_css_class("dim-label")
        preview_box.append(self.preview_dims_label)
        preview_frame.set_child(preview_box)
        root.append(preview_frame)

        note = Gtk.Label(
            label="Each placed cabinet & appliance can be selected and edited individually afterward.",
            xalign=0,
            wrap=True,
        )
        note.add_css_class("dim-label")
        root.append(note)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        single_btn = Gtk.Button(label="Single Cabinet / Appliance...")
        single_btn.set_tooltip_text("Pick an individual cabinet, sink, or appliance instead of a full layout")
        single_btn.connect("clicked", lambda _b: self._switch_to_single_browser())
        btns.append(single_btn)

        spacer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        spacer.set_hexpand(True)
        btns.append(spacer)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.connect("clicked", lambda _b: self.close())
        btns.append(cancel_btn)

        apply_btn = Gtk.Button(label="Place Layout")
        apply_btn.add_css_class("suggested-action")
        apply_btn.connect("clicked", lambda _b: self.apply_config())
        btns.append(apply_btn)
        root.append(btns)

        self.preset_combo.connect("changed", lambda _w: self._sync_live_preview())
        self.run_a_spin.connect("value-changed", lambda _w: self._sync_live_preview())
        self.run_b_spin.connect("value-changed", lambda _w: self._sync_live_preview())
        self.material_combo.connect("changed", lambda _w: self._sync_live_preview())
        self.rot_combo.connect("changed", lambda _w: self._sync_live_preview())
        self.uppers_switch.connect("notify::active", lambda _w, _p: self._sync_live_preview())
        self.appliances_switch.connect("notify::active", lambda _w, _p: self._sync_live_preview())

        self._block_live_sync = False
        self._sync_live_preview()

    def _draw_preview(self, _area, cr, width: int, height: int) -> None:
        """Render a scaled top-down preview of the active kitchen/vanity layout."""
        cr.save()
        try:
            cr.set_source_rgb(0.98, 0.98, 0.97)
            cr.paint()
            cfg = self.get_config()
            items = generate_kitchen_or_vanity_layout(
                layout_type=cfg["layout_type"],
                origin=(0.0, 0.0),
                rotation_deg=cfg["rotation_deg"],
                run_a=cfg["run_a"],
                run_b=cfg["run_b"],
                include_uppers=cfg["include_uppers"],
                include_appliances=cfg["include_appliances"],
                countertop_material=cfg["countertop_material"],
            )
            if not items:
                self.preview_dims_label.set_text("")
                return
            xs: list[float] = []
            ys: list[float] = []
            for it in items:
                for px, py in it.world_corners(include_overhang=True):
                    xs.append(px)
                    ys.append(py)
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            span_x = max(12.0, max_x - min_x)
            span_y = max(12.0, max_y - min_y)
            if is_metric():
                dims_lbl = f"{format_metric(span_x)} × {format_metric(span_y)}"
            else:
                dims_lbl = f'{span_x:.0f}" × {span_y:.0f}"'
            self.preview_dims_label.set_text(f"{dims_lbl} ({len(items)} items)")

            pad = 14.0
            avail_w = max(20.0, float(width) - 2.0 * pad)
            avail_h = max(20.0, float(height) - 2.0 * pad)
            scale = min(avail_w / span_x, avail_h / span_y)
            cx_m = 0.5 * (min_x + max_x)
            cy_m = 0.5 * (min_y + max_y)
            cr.translate(0.5 * float(width), 0.5 * float(height))
            cr.scale(scale, scale)
            cr.translate(-cx_m, -cy_m)
            draw_fixture_list(cr, items, max(scale, 0.2))
        finally:
            cr.restore()

    def _sync_live_preview(self) -> None:
        """Immediately refresh both the dialog preview and the live canvas layout ghost."""
        if getattr(self, "_block_live_sync", False):
            return
        if hasattr(self, "preview_area"):
            self.preview_area.queue_draw()
        cfg = self.get_config()
        if self.canvas is not None:
            self.canvas.pending_layout_config = cfg
            self.canvas.active_fixture_rotation = cfg["rotation_deg"]
            if getattr(self.canvas, "tool_mode", None) != "add_kitchen_layout" and hasattr(
                self.canvas, "set_tool_mode"
            ):
                self.canvas.set_tool_mode("add_kitchen_layout")
            if hasattr(self.canvas, "refresh_kitchen_layout_preview"):
                self.canvas.refresh_kitchen_layout_preview()
            else:
                self.canvas.queue_draw()

    def _switch_to_single_browser(self) -> None:
        parent = self.get_transient_for()
        canvas = self.canvas
        callback = self.on_open_single_browser
        self.close()
        if canvas is not None:
            canvas.active_fixture_type = "base_cabinet"
            if hasattr(canvas, "set_tool_mode"):
                canvas.set_tool_mode("add_fixture")
        if callable(callback):
            callback("kitchen_cabinet", "base_cabinet")
            return
        dlg = FixtureBrowserDialog(parent, canvas)
        dlg.select_category_and_symbol("kitchen_cabinet", "base_cabinet")
        dlg.present()

    def get_config(self) -> dict:
        return {
            "layout_type": self.preset_combo.get_active_id() or "one_wall",
            "run_a": float(self._run_a_adapter.read_inches()),
            "run_b": float(self._run_b_adapter.read_inches()),
            "countertop_material": self.material_combo.get_active_id() or "quartz",
            "rotation_deg": float(self.rot_combo.get_active_id() or "0"),
            "include_uppers": bool(self.uppers_switch.get_active()),
            "include_appliances": bool(self.appliances_switch.get_active()),
        }

    def apply_config(self) -> dict:
        cfg = self.get_config()
        if self.canvas is not None:
            self.canvas.pending_layout_config = cfg
            self.canvas.active_fixture_rotation = cfg["rotation_deg"]
            if hasattr(self.canvas, "set_tool_mode"):
                self.canvas.set_tool_mode("add_kitchen_layout")
            if hasattr(self.canvas, "refresh_kitchen_layout_preview"):
                self.canvas.refresh_kitchen_layout_preview()
        if callable(self.on_configured):
            self.on_configured(cfg)
        self.close()
        return cfg
