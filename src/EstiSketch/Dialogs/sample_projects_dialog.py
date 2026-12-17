"""Searchable GTK4 Example Projects Gallery dialog for EstiSketch."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Pango  # noqa: E402

from ..sample_projects import SampleProject, discover_sample_projects  # noqa: E402


class SampleProjectsDialog(Gtk.Window):
    """Searchable browser showcasing built-in example projects and starter plans."""

    def __init__(
        self,
        parent: Gtk.Window | None,
        *,
        on_open_sample: Callable[[str], None] | None = None,
        examples_root: str | None = None,
    ) -> None:
        super().__init__(
            title="Example Projects Gallery",
            transient_for=parent,
        )
        self.set_default_size(640, 520)
        self._on_open_sample = on_open_sample
        self._samples: list[SampleProject] = discover_sample_projects(examples_root)
        self._row_samples: dict[Gtk.ListBoxRow, SampleProject] = {}
        self.selected_sample_id: str = (
            self._samples[0].sample_id if self._samples else ""
        )

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        root.set_margin_top(12)
        root.set_margin_bottom(12)
        root.set_margin_start(14)
        root.set_margin_end(14)
        self.set_child(root)

        intro = Gtk.Label(
            label=(
                "Explore complete architectural sample plans to inspect EstiSketch's 2D drafting, "
                "roofs, stairs, 3D materials, and takeoff structure."
            ),
            xalign=0.0,
            wrap=True,
        )
        intro.add_css_class("dim-label")
        root.append(intro)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(
            "Search example houses (colonial, curved sunroom, chalet, loft, spiral stairs...)"
        )
        self.search_entry.connect("search-changed", lambda _e: self._populate())
        root.append(self.search_entry)

        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.listbox = Gtk.ListBox()
        self.listbox.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.listbox.connect("row-selected", self._on_row_selected)
        self.listbox.connect("row-activated", self._on_row_activated)
        scroll.set_child(self.listbox)
        root.append(scroll)

        note = Gtk.Label(
            label="Example projects open as a fresh copy — use Save As to save your own edits.",
            xalign=0.0,
            wrap=True,
        )
        note.add_css_class("dim-label")
        root.append(note)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.count_lbl = Gtk.Label(label="", xalign=0.0)
        self.count_lbl.add_css_class("dim-label")
        self.count_lbl.set_hexpand(True)
        footer.append(self.count_lbl)

        close_btn = Gtk.Button(label="Close")
        close_btn.connect("clicked", lambda _b: self.close())
        footer.append(close_btn)

        self.open_btn = Gtk.Button(label="Open Example")
        self.open_btn.add_css_class("suggested-action")
        self.open_btn.connect("clicked", self._on_open_clicked)
        footer.append(self.open_btn)
        root.append(footer)

        self._populate()

    def _populate(self) -> None:
        while True:
            ch = self.listbox.get_first_child()
            if ch is None:
                break
            self.listbox.remove(ch)
        self._row_samples.clear()

        query = self.search_entry.get_text().strip().lower()
        matches: list[SampleProject] = []
        for sample in self._samples:
            hay = f"{sample.title} {sample.category} {sample.description} {sample.sample_id}"
            if query and query not in hay.lower():
                continue
            matches.append(sample)

        self.count_lbl.set_label(f"{len(matches)} example(s)")
        self.open_btn.set_sensitive(bool(matches))

        if not matches:
            empty_row = Gtk.ListBoxRow()
            empty_lbl = Gtk.Label(
                label="No matching example projects found.",
                xalign=0.5,
            )
            empty_lbl.set_margin_top(24)
            empty_lbl.set_margin_bottom(24)
            empty_lbl.add_css_class("dim-label")
            empty_row.set_child(empty_lbl)
            empty_row.set_selectable(False)
            empty_row.set_activatable(False)
            self.listbox.append(empty_row)
            return

        selected_still_visible = False
        for sample in matches:
            row = Gtk.ListBoxRow()
            vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            vbox.set_margin_top(8)
            vbox.set_margin_bottom(8)
            vbox.set_margin_start(10)
            vbox.set_margin_end(10)

            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            title = Gtk.Label(label=sample.title, xalign=0.0)
            title.add_css_class("heading")
            title.set_hexpand(True)
            title.set_ellipsize(Pango.EllipsizeMode.END)
            top.append(title)

            badge = Gtk.Label(label=sample.category)
            badge.add_css_class("dim-label")
            top.append(badge)
            vbox.append(top)

            desc = Gtk.Label(label=sample.description, xalign=0.0, wrap=True)
            desc.add_css_class("dim-label")
            vbox.append(desc)

            row.set_child(vbox)
            self._row_samples[row] = sample
            self.listbox.append(row)
            if sample.sample_id == self.selected_sample_id:
                self.listbox.select_row(row)
                selected_still_visible = True

        if not selected_still_visible and self._row_samples:
            first_row = next(iter(self._row_samples))
            self.listbox.select_row(first_row)
            self.selected_sample_id = self._row_samples[first_row].sample_id

    def _on_row_selected(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is not None and row in self._row_samples:
            self.selected_sample_id = self._row_samples[row].sample_id

    def _on_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        if row in self._row_samples:
            self.selected_sample_id = self._row_samples[row].sample_id
            self._trigger_open()

    def _on_open_clicked(self, _btn: Gtk.Button) -> None:
        self._trigger_open()

    def _trigger_open(self) -> None:
        sid = self.selected_sample_id.strip()
        if not sid:
            return
        if callable(self._on_open_sample):
            self._on_open_sample(sid)
        self.close()
