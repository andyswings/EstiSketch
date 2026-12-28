"""Searchable, structured GTK4 Help Center window for EstiSketch."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from ..help_content import (  # noqa: E402
    HELP_TOPICS,
    KEYBOARD_SHORTCUTS,
    STARTER_TUTORIALS,
    TOOL_GUIDES,
    HelpTopic,
    SearchResult,
    get_tool_guide,
    resolve_topic_for_tool,
    search_help,
)
from ..sample_projects import find_sample_by_id  # noqa: E402
from ..version import (  # noqa: E402
    VIDEO_TUTORIALS_URL,
    YOUTUBE_CHANNEL_URL,
    __version__,
)
from ._tab_memory import bind_stack_tab_memory  # noqa: E402
from .url_launcher import open_external_url  # noqa: E402


def _escape(text: str) -> str:
    """Escape plain text for safe inclusion inside Pango markup."""
    return GLib.markup_escape_text(text or "")


def _make_section_header(title: str) -> Gtk.ListBoxRow:
    """Create a non-selectable sidebar category header row."""
    row = Gtk.ListBoxRow()
    row.set_selectable(False)
    row.set_activatable(False)
    lbl = Gtk.Label()
    lbl.set_markup(f"<small><b>{_escape(title.upper())}</b></small>")
    lbl.set_xalign(0.0)
    lbl.set_margin_start(10)
    lbl.set_margin_end(10)
    lbl.set_margin_top(10)
    lbl.set_margin_bottom(4)
    lbl.add_css_class("dim-label")
    row.set_child(lbl)
    return row


def _make_nav_row(title: str, subtitle: str = "") -> Gtk.ListBoxRow:
    """Create one selectable sidebar navigation row."""
    row = Gtk.ListBoxRow()
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    box.set_margin_start(12)
    box.set_margin_end(10)
    box.set_margin_top(6)
    box.set_margin_bottom(6)

    lbl = Gtk.Label(label=title)
    lbl.set_xalign(0.0)
    lbl.set_wrap(True)
    box.append(lbl)

    if subtitle:
        sub = Gtk.Label(label=subtitle)
        sub.set_xalign(0.0)
        sub.set_wrap(True)
        sub.add_css_class("dim-label")
        box.append(sub)

    row.set_child(box)
    return row


def _build_topic_page(
    topic: HelpTopic,
    on_select_tools: Callable[[], None],
) -> Gtk.Widget:
    """Build the scrollable detail view for a single ``HelpTopic``."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.set_margin_start(22)
    box.set_margin_end(22)
    box.set_margin_top(18)
    box.set_margin_bottom(22)

    cat_lbl = Gtk.Label()
    cat_lbl.set_markup(f"<small><b>{_escape(topic.category.upper())}</b></small>")
    cat_lbl.set_xalign(0.0)
    cat_lbl.add_css_class("dim-label")
    box.append(cat_lbl)

    title_lbl = Gtk.Label()
    title_lbl.set_markup(f"<span size='x-large'><b>{_escape(topic.title)}</b></span>")
    title_lbl.set_xalign(0.0)
    title_lbl.set_wrap(True)
    box.append(title_lbl)

    summary_lbl = Gtk.Label(label=topic.summary)
    summary_lbl.set_xalign(0.0)
    summary_lbl.set_wrap(True)
    box.append(summary_lbl)

    box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    for sec in topic.sections:
        sec_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        sec_title = Gtk.Label()
        sec_title.set_markup(f"<span size='large'><b>{_escape(sec.title)}</b></span>")
        sec_title.set_xalign(0.0)
        sec_title.set_wrap(True)
        sec_box.append(sec_title)

        body_lbl = Gtk.Label(label=sec.body)
        body_lbl.set_xalign(0.0)
        body_lbl.set_wrap(True)
        body_lbl.set_selectable(True)
        sec_box.append(body_lbl)

        for tip in sec.tips:
            tip_lbl = Gtk.Label()
            tip_lbl.set_markup(f"<b>Tip:</b> {_escape(tip)}")
            tip_lbl.set_xalign(0.0)
            tip_lbl.set_wrap(True)
            tip_lbl.set_margin_start(10)
            tip_lbl.add_css_class("dim-label")
            sec_box.append(tip_lbl)

        box.append(sec_box)

    if topic.related_tools:
        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        rel_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rel_lbl = Gtk.Label()
        rel_lbl.set_markup("<b>Related Tools:</b>")
        rel_box.append(rel_lbl)

        names: list[str] = []
        for tool_id in topic.related_tools:
            guide = get_tool_guide(tool_id)
            if guide is not None:
                names.append(f"{guide.name} ({guide.shortcut})")
        tools_text = Gtk.Label(label=", ".join(names))
        tools_text.set_xalign(0.0)
        tools_text.set_wrap(True)
        tools_text.set_hexpand(True)
        rel_box.append(tools_text)

        view_btn = Gtk.Button(label="Open Tool Reference")
        view_btn.connect("clicked", lambda _b: on_select_tools())
        rel_box.append(view_btn)
        box.append(rel_box)

    return box


def _build_tool_reference_page() -> Gtk.Widget:
    """Build the filterable Tool Reference page reusing ``TOOL_HINTS``."""
    outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    outer.set_margin_start(22)
    outer.set_margin_end(22)
    outer.set_margin_top(18)
    outer.set_margin_bottom(22)

    title_lbl = Gtk.Label()
    title_lbl.set_markup("<span size='x-large'><b>Tool Reference &amp; Hints</b></span>")
    title_lbl.set_xalign(0.0)
    outer.append(title_lbl)

    intro = Gtk.Label(
        label=(
            "Every canvas tool displays live guidance in the bottom status bar. "
            "Filter by toolset below to inspect shortcuts and step-by-step usage."
        )
    )
    intro.set_xalign(0.0)
    intro.set_wrap(True)
    outer.append(intro)

    filter_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    filter_bar.add_css_class("linked")
    outer.append(filter_bar)

    cards_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    outer.append(cards_box)

    card_rows: list[tuple[str, Gtk.Box]] = []
    for guide in TOOL_GUIDES:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        card.set_margin_top(4)
        card.set_margin_bottom(6)

        head_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label()
        name_lbl.set_markup(
            f"<b>{_escape(guide.name)}</b>  "
            f"<small>[{_escape(guide.toolset)}]</small>"
        )
        name_lbl.set_xalign(0.0)
        name_lbl.set_hexpand(True)
        head_row.append(name_lbl)

        key_lbl = Gtk.Label()
        key_lbl.set_markup(f"<tt><b>{_escape(guide.shortcut)}</b></tt>")
        head_row.append(key_lbl)
        card.append(head_row)

        idle_lbl = Gtk.Label()
        idle_lbl.set_markup(f"<b>Start:</b> {_escape(guide.idle_hint)}")
        idle_lbl.set_xalign(0.0)
        idle_lbl.set_wrap(True)
        card.append(idle_lbl)

        if guide.active_hint and guide.active_hint != guide.idle_hint:
            active_lbl = Gtk.Label()
            active_lbl.set_markup(f"<b>While active:</b> {_escape(guide.active_hint)}")
            active_lbl.set_xalign(0.0)
            active_lbl.set_wrap(True)
            card.append(active_lbl)

        if guide.notes:
            notes_lbl = Gtk.Label(label=guide.notes)
            notes_lbl.set_xalign(0.0)
            notes_lbl.set_wrap(True)
            notes_lbl.add_css_class("dim-label")
            card.append(notes_lbl)

        card.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
        cards_box.append(card)
        card_rows.append((guide.toolset, card))

    def _apply_filter(toolset_name: str) -> None:
        for ts, card_widget in card_rows:
            card_widget.set_visible(toolset_name == "All" or ts == toolset_name)

    first_btn: Gtk.ToggleButton | None = None
    for label in ("All", "Main", "Interior Design", "Annotation", "Roof", "Blueprint"):
        btn = Gtk.ToggleButton(label=label)
        if first_btn is None:
            first_btn = btn
            btn.set_active(True)
        else:
            btn.set_group(first_btn)
        btn.connect(
            "toggled",
            lambda b, ts=label: _apply_filter(ts) if b.get_active() else None,
        )
        filter_bar.append(btn)

    return outer


def _build_shortcuts_page() -> Gtk.Widget:
    """Build the categorized 2D & 3D Keyboard Shortcuts cheat sheet page."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    box.set_margin_start(22)
    box.set_margin_end(22)
    box.set_margin_top(18)
    box.set_margin_bottom(22)

    title_lbl = Gtk.Label()
    title_lbl.set_markup("<span size='x-large'><b>Keyboard Shortcuts Cheat Sheet</b></span>")
    title_lbl.set_xalign(0.0)
    box.append(title_lbl)

    grouped: dict[str, list[tuple[str, str, str]]] = {}
    for entry in KEYBOARD_SHORTCUTS:
        grouped.setdefault(entry.category, []).append(
            (entry.keys, entry.action, entry.context)
        )

    for category, rows in grouped.items():
        cat_lbl = Gtk.Label()
        cat_lbl.set_markup(f"<span size='large'><b>{_escape(category)}</b></span>")
        cat_lbl.set_xalign(0.0)
        box.append(cat_lbl)

        grid = Gtk.Grid(column_spacing=18, row_spacing=6)
        for row_idx, (keys, action, context) in enumerate(rows):
            key_lbl = Gtk.Label()
            key_lbl.set_markup(f"<tt><b>{_escape(keys)}</b></tt>")
            key_lbl.set_xalign(0.0)
            key_lbl.set_size_request(190, -1)
            grid.attach(key_lbl, 0, row_idx, 1, 1)

            act_lbl = Gtk.Label(label=action)
            act_lbl.set_xalign(0.0)
            act_lbl.set_hexpand(True)
            act_lbl.set_wrap(True)
            grid.attach(act_lbl, 1, row_idx, 1, 1)

            ctx_lbl = Gtk.Label(label=context)
            ctx_lbl.set_xalign(1.0)
            ctx_lbl.add_css_class("dim-label")
            grid.attach(ctx_lbl, 2, row_idx, 1, 1)

        box.append(grid)
        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    return box


def _build_tutorials_page(
    on_open_sample: Callable[[str], None] | None,
    parent_window: Gtk.Window | None = None,
) -> Gtk.Widget:
    """Build the step-by-step Starter Tutorials page."""
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
    box.set_margin_start(22)
    box.set_margin_end(22)
    box.set_margin_top(18)
    box.set_margin_bottom(22)

    title_lbl = Gtk.Label()
    title_lbl.set_markup("<span size='x-large'><b>Starter Tutorials</b></span>")
    title_lbl.set_xalign(0.0)
    box.append(title_lbl)

    intro = Gtk.Label(
        label=(
            "Follow these quick walkthroughs to build confidence with core drafting, "
            "kitchen/fixture layout, multi-story stairs, and 3D workflows."
        )
    )
    intro.set_xalign(0.0)
    intro.set_wrap(True)
    box.append(intro)

    if VIDEO_TUTORIALS_URL or YOUTUBE_CHANNEL_URL:
        video_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        if VIDEO_TUTORIALS_URL:
            playlist_btn = Gtk.Button(label="Watch Video Tutorials (YouTube)")
            playlist_btn.add_css_class("suggested-action")
            playlist_btn.set_tooltip_text(VIDEO_TUTORIALS_URL)
            playlist_btn.connect(
                "clicked",
                lambda _b: open_external_url(VIDEO_TUTORIALS_URL, parent_window),
            )
            video_row.append(playlist_btn)
        if YOUTUBE_CHANNEL_URL:
            channel_btn = Gtk.Button(label="EstiSketch YouTube Channel")
            channel_btn.set_tooltip_text(YOUTUBE_CHANNEL_URL)
            channel_btn.connect(
                "clicked",
                lambda _b: open_external_url(YOUTUBE_CHANNEL_URL, parent_window),
            )
            video_row.append(channel_btn)
        box.append(video_row)

    for tutorial in STARTER_TUTORIALS:
        box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

        tut_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

        tut_title = Gtk.Label()
        tut_title.set_markup(
            f"<span size='large'><b>{_escape(tutorial.title)}</b></span>  "
            f"<small>({_escape(tutorial.duration)})</small>"
        )
        tut_title.set_xalign(0.0)
        tut_title.set_wrap(True)
        tut_title.set_hexpand(True)
        header_row.append(tut_title)

        sample_id = tutorial.recommended_sample_id
        if sample_id and on_open_sample is not None:
            if find_sample_by_id(sample_id) is not None:
                sample_btn = Gtk.Button(label="Load Sample Project")
                sample_btn.set_tooltip_text(
                    "Open the matching built-in sample project in the editor."
                )
                sample_btn.connect(
                    "clicked", lambda _b, sid=sample_id: on_open_sample(sid)
                )
                header_row.append(sample_btn)

        tut_box.append(header_row)

        sum_lbl = Gtk.Label(label=tutorial.summary)
        sum_lbl.set_xalign(0.0)
        sum_lbl.set_wrap(True)
        sum_lbl.add_css_class("dim-label")
        tut_box.append(sum_lbl)

        for step in tutorial.steps:
            step_lbl = Gtk.Label()
            step_lbl.set_markup(
                f"<b>{step.step_number}. {_escape(step.title)}</b> — "
                f"{_escape(step.instruction)}"
            )
            step_lbl.set_xalign(0.0)
            step_lbl.set_wrap(True)
            step_lbl.set_margin_start(8)
            tut_box.append(step_lbl)

            if step.tip:
                tip_lbl = Gtk.Label()
                tip_lbl.set_markup(f"<i>Tip: {_escape(step.tip)}</i>")
                tip_lbl.set_xalign(0.0)
                tip_lbl.set_wrap(True)
                tip_lbl.set_margin_start(22)
                tip_lbl.add_css_class("dim-label")
                tut_box.append(tip_lbl)

        box.append(tut_box)

    return box


def create_help_dialog(
    parent: Gtk.Window | None,
    *,
    active_tool: str | None = None,
    initial_page: str | None = None,
    on_open_sample: Callable[[str], None] | None = None,
    on_report_bug: Callable[[], None] | None = None,
    on_about: Callable[[], None] | None = None,
    on_welcome_panel: Callable[[], None] | None = None,
) -> Gtk.Window:
    """Create and return the non-modal searchable EstiSketch Help Center window."""
    window = Gtk.Window(
        title=f"EstiSketch {__version__} — Help Center",
        transient_for=parent,
        modal=False,
    )
    window.set_default_size(920, 640)
    window.set_resizable(True)

    root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    window.set_child(root_box)

    # Top search bar + optional contextual active-tool banner.
    top_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    top_bar.set_margin_start(14)
    top_bar.set_margin_end(14)
    top_bar.set_margin_top(12)
    top_bar.set_margin_bottom(10)

    search_entry = Gtk.SearchEntry()
    search_entry.set_placeholder_text(
        "Search documentation, tools, shortcuts, or tutorials..."
    )
    search_entry.set_hexpand(True)
    top_bar.append(search_entry)

    active_guide = get_tool_guide(active_tool)
    if active_guide is not None:
        banner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        banner_lbl = Gtk.Label()
        banner_lbl.set_markup(
            f"<b>Active Tool: {_escape(active_guide.name)} "
            f"({_escape(active_guide.shortcut)})</b> — "
            f"{_escape(active_guide.idle_hint)}"
        )
        banner_lbl.set_xalign(0.0)
        banner_lbl.set_wrap(True)
        banner_lbl.set_hexpand(True)
        banner.append(banner_lbl)

        banner_btn = Gtk.Button(label="View Tool Reference")
        banner.append(banner_btn)
        top_bar.append(banner)
    else:
        banner_btn = None

    root_box.append(top_bar)
    root_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))

    # Main navigation + content split.
    body_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
    body_box.set_hexpand(True)
    body_box.set_vexpand(True)
    root_box.append(body_box)

    nav_scroll = Gtk.ScrolledWindow()
    nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    nav_scroll.set_size_request(240, -1)
    nav_scroll.set_vexpand(True)

    nav_list = Gtk.ListBox()
    nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
    nav_scroll.set_child(nav_list)
    body_box.append(nav_scroll)
    body_box.append(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))

    content_scroll = Gtk.ScrolledWindow()
    content_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    content_scroll.set_hexpand(True)
    content_scroll.set_vexpand(True)

    stack = Gtk.Stack()
    stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
    stack.set_hexpand(True)
    stack.set_vexpand(True)
    content_scroll.set_child(stack)
    body_box.append(content_scroll)

    row_to_page: dict[Gtk.ListBoxRow, str] = {}
    page_to_row: dict[str, Gtk.ListBoxRow] = {}

    def _select_page(page_id: str) -> None:
        stack.set_visible_child_name(page_id)
        target_row = page_to_row.get(page_id)
        if target_row is not None and nav_list.get_selected_row() is not target_row:
            nav_list.select_row(target_row)
        adj = content_scroll.get_vadjustment()
        if adj is not None:
            adj.set_value(0.0)

    # Populate navigation & topic pages.
    nav_list.append(_make_section_header("Documentation"))
    for topic in HELP_TOPICS:
        page_id = f"topic:{topic.topic_id}"
        row = _make_nav_row(topic.title, topic.category)
        nav_list.append(row)
        row_to_page[row] = page_id
        page_to_row[page_id] = row
        stack.add_named(
            _build_topic_page(topic, lambda: _select_page("tools")),
            page_id,
        )

    nav_list.append(_make_section_header("References"))
    ref_items = (
        ("tools", "Tool Reference", "Live hints & toolset guide"),
        ("shortcuts", "Keyboard Shortcuts", "2D & 3D cheat sheet"),
        ("tutorials", "Starter Tutorials", "Step-by-step walkthroughs"),
    )
    for page_id, title, sub in ref_items:
        row = _make_nav_row(title, sub)
        nav_list.append(row)
        row_to_page[row] = page_id
        page_to_row[page_id] = row

    stack.add_named(_build_tool_reference_page(), "tools")
    stack.add_named(_build_shortcuts_page(), "shortcuts")
    stack.add_named(_build_tutorials_page(on_open_sample, window), "tutorials")

    if banner_btn is not None:
        banner_btn.connect("clicked", lambda _b: _select_page("tools"))

    # Search results view.
    search_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
    search_box.set_margin_start(22)
    search_box.set_margin_end(22)
    search_box.set_margin_top(18)
    search_box.set_margin_bottom(22)

    search_heading = Gtk.Label()
    search_heading.set_markup("<span size='x-large'><b>Search Results</b></span>")
    search_heading.set_xalign(0.0)
    search_box.append(search_heading)

    search_listbox = Gtk.ListBox()
    search_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
    search_listbox.add_css_class("boxed-list")
    search_box.append(search_listbox)
    stack.add_named(search_box, "search")

    default_page = f"topic:{resolve_topic_for_tool(active_tool)}"
    last_selected_page = (
        initial_page if initial_page and initial_page in page_to_row else default_page
    )

    def _on_nav_selected(_listbox: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        nonlocal last_selected_page
        if row is None:
            return
        page_id = row_to_page.get(row)
        if page_id is None:
            return
        last_selected_page = page_id
        if search_entry.get_text().strip():
            search_entry.set_text("")
        _select_page(page_id)

    nav_list.connect("row-selected", _on_nav_selected)

    def _navigate_to_result(res: SearchResult) -> None:
        nonlocal last_selected_page
        if res.kind == "topic":
            target = f"topic:{res.target_id}"
        elif res.kind == "tool":
            target = "tools"
        elif res.kind == "shortcut":
            target = "shortcuts"
        else:
            target = "tutorials"
        last_selected_page = target
        search_entry.set_text("")
        _select_page(target)

    def _on_search_changed(entry: Gtk.SearchEntry) -> None:
        query = entry.get_text().strip()
        while True:
            child = search_listbox.get_first_child()
            if child is None:
                break
            search_listbox.remove(child)

        if not query:
            _select_page(last_selected_page)
            return

        matches = search_help(query)
        search_heading.set_markup(
            f"<span size='x-large'><b>Search Results ({len(matches)})</b></span>"
        )
        if not matches:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_activatable(False)
            empty_lbl = Gtk.Label(
                label=f"No help entries matched \"{query}\". Try another keyword."
            )
            empty_lbl.set_xalign(0.0)
            empty_lbl.set_margin_start(12)
            empty_lbl.set_margin_top(12)
            empty_lbl.set_margin_bottom(12)
            empty_lbl.add_css_class("dim-label")
            empty_row.set_child(empty_lbl)
            search_listbox.append(empty_row)
        else:
            for res in matches[:30]:
                btn_row = Gtk.ListBoxRow()
                btn = Gtk.Button()
                btn.add_css_class("flat")
                inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                inner.set_margin_start(6)
                inner.set_margin_end(6)
                inner.set_margin_top(4)
                inner.set_margin_bottom(4)

                top_line = Gtk.Label()
                top_line.set_markup(
                    f"<b>{_escape(res.title)}</b>  "
                    f"<small>[{_escape(res.category)}]</small>"
                )
                top_line.set_xalign(0.0)
                top_line.set_wrap(True)
                inner.append(top_line)

                sub_line = Gtk.Label(label=res.subtitle)
                sub_line.set_xalign(0.0)
                sub_line.set_wrap(True)
                sub_line.add_css_class("dim-label")
                inner.append(sub_line)

                btn.set_child(inner)
                btn.connect("clicked", lambda _b, r=res: _navigate_to_result(r))
                btn_row.set_child(btn)
                search_listbox.append(btn_row)

        stack.set_visible_child_name("search")

    search_entry.connect("search-changed", _on_search_changed)

    # Bottom footer bar.
    root_box.append(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL))
    footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
    footer.set_margin_start(14)
    footer.set_margin_end(14)
    footer.set_margin_top(8)
    footer.set_margin_bottom(8)

    ver_lbl = Gtk.Label(label=f"EstiSketch {__version__}")
    ver_lbl.set_xalign(0.0)
    ver_lbl.set_hexpand(True)
    ver_lbl.set_selectable(True)
    ver_lbl.add_css_class("dim-label")
    footer.append(ver_lbl)

    if on_welcome_panel is not None:
        welcome_btn = Gtk.Button(label="Welcome Panel...")
        welcome_btn.set_tooltip_text("Open the EstiSketch Welcome Panel")
        welcome_btn.connect("clicked", lambda _b: on_welcome_panel())
        footer.append(welcome_btn)

    if on_about is not None:
        about_btn = Gtk.Button(label="About...")
        about_btn.set_tooltip_text("View EstiSketch version, license, and system info")
        about_btn.connect("clicked", lambda _b: on_about())
        footer.append(about_btn)

    if on_report_bug is not None:
        bug_btn = Gtk.Button(label="Report a Bug...")
        bug_btn.set_tooltip_text("Capture current view & diagnostics into a bug report")
        bug_btn.connect("clicked", lambda _b: on_report_bug())
        footer.append(bug_btn)

    close_btn = Gtk.Button(label="Close")
    close_btn.add_css_class("suggested-action")
    close_btn.connect("clicked", lambda _b: window.close())
    footer.append(close_btn)
    root_box.append(footer)

    # Escape clears active search first, otherwise closes the window.
    key_ctrl = Gtk.EventControllerKey.new()

    def _on_key(
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        _state: Gdk.ModifierType,
    ) -> bool:
        if keyval == Gdk.KEY_Escape:
            if search_entry.get_text().strip():
                search_entry.set_text("")
                return True
            window.close()
            return True
        return False

    key_ctrl.connect("key-pressed", _on_key)
    window.add_controller(key_ctrl)

    def _apply_initial_or_saved(page_id: str) -> None:
        nonlocal last_selected_page
        last_selected_page = page_id
        _select_page(page_id)

    _select_page(last_selected_page)
    bind_stack_tab_memory(
        stack,
        "estisketch.help",
        explicit_page=initial_page,
        ignore_names=("search",),
        apply_page=_apply_initial_or_saved,
    )
    window.select_page = _apply_initial_or_saved  # type: ignore[attr-defined]
    return window
