"""Headless unit tests for Help Center content/search and bundled Sample Projects."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from EstiSketch import config, sample_projects
from EstiSketch.Canvas.canvas_area import CanvasArea
from EstiSketch.Resources.tool_hints import TOOL_HINTS
from EstiSketch.help_content import (
    HELP_TOPICS,
    KEYBOARD_SHORTCUTS,
    STARTER_TUTORIALS,
    TOOL_GUIDES,
    get_tool_guide,
    get_topic_by_id,
    resolve_topic_for_tool,
    search_help,
)
from EstiSketch.project_io import open_project
from EstiSketch.sample_projects import (
    discover_sample_projects,
    find_examples_root,
    find_sample_by_id,
    group_samples_by_category,
)


def test_help_topics_and_tool_guides_integrity() -> None:
    topic_ids = [t.topic_id for t in HELP_TOPICS]
    assert len(topic_ids) == len(set(topic_ids))
    assert len(HELP_TOPICS) >= 8
    for topic in HELP_TOPICS:
        assert topic.title.strip()
        assert topic.summary.strip()
        assert len(topic.sections) >= 1
        assert get_topic_by_id(topic.topic_id) == topic

    assert get_topic_by_id("nonexistent_topic") is None

    # Every tool guide must exist, map to a valid topic, and reuse TOOL_HINTS
    for guide in TOOL_GUIDES:
        assert guide.idle_hint == TOOL_HINTS[guide.tool_id]
        assert get_tool_guide(guide.tool_id) == guide
        resolved = resolve_topic_for_tool(guide.tool_id)
        assert get_topic_by_id(resolved) is not None

    assert resolve_topic_for_tool(None) == "getting_started"
    assert resolve_topic_for_tool("unknown_mode") == "getting_started"
    assert get_tool_guide(None) is None


def test_keyboard_shortcuts_and_tutorials_integrity() -> None:
    assert len(KEYBOARD_SHORTCUTS) >= 30
    keys_seen = set()
    for sc in KEYBOARD_SHORTCUTS:
        assert sc.keys.strip()
        assert sc.action.strip()
        assert sc.category.strip()
        assert sc.context in ("2D", "3D", "2D & 3D")
        keys_seen.add(sc.keys)
    assert "Ctrl+Z" in keys_seen
    assert "F1" in keys_seen

    assert len(STARTER_TUTORIALS) == 3
    for tutorial in STARTER_TUTORIALS:
        assert tutorial.steps
        step_nums = [s.step_number for s in tutorial.steps]
        assert step_nums == list(range(1, len(tutorial.steps) + 1))
        assert isinstance(tutorial.recommended_sample_id, str)
        if tutorial.recommended_sample_id:
            resolved = find_sample_by_id(tutorial.recommended_sample_id)
            if resolved is not None:
                assert resolved.path.is_file()


def test_help_search_relevance_and_edge_cases() -> None:
    assert search_help("") == []
    assert search_help("   ") == []
    assert search_help("zzzzqxj_nonexistent_token") == []

    for query in (
        "curved wall",
        "blender",
        "walkthrough",
        "Ctrl+Z",
        "kitchen",
        "ray trace",
        "opengl",
        "render studio",
        "command palette",
        "contextual action bar",
        "mcp",
        "railing",
        "beam",
        "column",
    ):
        results = search_help(query)
        assert results, f"Expected search hits for {query!r}"
        scores = [r.score for r in results]
        assert scores == sorted(scores, reverse=True)

    for tool_id in ("add_column", "add_column_array", "add_beam", "add_railing"):
        assert get_tool_guide(tool_id) is not None
        assert resolve_topic_for_tool(tool_id) == "stairs_and_roofs"


def test_discover_and_group_built_in_samples() -> None:
    samples = discover_sample_projects()
    assert len(samples) >= 1

    grouped = group_samples_by_category(samples)
    assert grouped
    assert sum(len(items) for items in grouped.values()) == len(samples)

    for sample in samples:
        assert sample.path.is_file()
        assert sample.path.suffix.lower() in (".xml", ".esk")
        assert sample.title.strip()
        assert sample.category.strip()
        assert find_sample_by_id(sample.sample_id) == sample

    assert find_sample_by_id("") is None
    assert find_sample_by_id("demo_houses/does_not_exist") is None


def test_sample_project_loads_into_canvas() -> None:
    samples = discover_sample_projects()
    assert samples
    sample = samples[0]

    canvas = CanvasArea(SimpleNamespace(**config.DEFAULT_SETTINGS))
    open_project(canvas, str(sample.path))
    assert sum(len(ws) for ws in canvas.wall_sets) > 0
    assert len(canvas.rooms) > 0
    assert len(canvas.levels) >= 1


def test_discover_samples_custom_root_fallback(tmp_path: Path) -> None:
    custom_dir = tmp_path / "custom_plans"
    custom_dir.mkdir(parents=True)
    (custom_dir / "ad_unit_studio.esk").write_bytes(b"placeholder")
    (custom_dir / "ignore_me.py").write_text("print('ignore')", encoding="utf-8")

    found = discover_sample_projects(tmp_path)
    assert len(found) == 1
    assert found[0].sample_id == "custom_plans/ad_unit_studio"
    assert found[0].category == "Custom Plans"
    assert found[0].title == "Ad Unit Studio"


def test_discover_samples_prefers_esk_over_xml_same_stem(tmp_path: Path) -> None:
    custom_dir = tmp_path / "demo_houses"
    custom_dir.mkdir(parents=True)
    xml_path = custom_dir / "plan.xml"
    esk_path = custom_dir / "plan.esk"
    xml_path.write_text("<Project/>", encoding="utf-8")
    esk_path.write_bytes(b"PK\x03\x04placeholder")

    found = discover_sample_projects(tmp_path)
    assert len(found) == 1
    assert found[0].sample_id == "demo_houses/plan"
    assert found[0].path == esk_path


def test_curated_showcase_examples_and_appimage_root_discovery(
    tmp_path: Path, monkeypatch: object
) -> None:
    """All 8 showcase demo houses resolve with curated descriptions and AppImage/MEIPASS roots."""
    import pytest

    mp = pytest.MonkeyPatch() if not hasattr(monkeypatch, "setattr") else monkeypatch
    demo_samples = [
        s for s in discover_sample_projects() if s.sample_id.startswith("demo_houses/")
    ]
    assert len(demo_samples) == 8
    for sample in demo_samples:
        assert not sample.description.startswith("Bundled sample project")

    # Help tutorials must resolve to real bundled samples
    for tutorial in STARTER_TUTORIALS:
        assert tutorial.recommended_sample_id
        assert find_sample_by_id(tutorial.recommended_sample_id) is not None

    # Empty _MEIPASS/examples is skipped in favor of populated APPDIR fallback
    meipass_dir = tmp_path / "meipass"
    (meipass_dir / "examples").mkdir(parents=True)
    appdir = tmp_path / "appdir"
    appdir_demo = appdir / "usr" / "share" / "estisketch" / "examples" / "demo_houses"
    appdir_demo.mkdir(parents=True)
    (appdir_demo / "showcase.esk").write_bytes(b"PK\x03\x04test")

    mp.setattr(sample_projects.sys, "_MEIPASS", str(meipass_dir), raising=False)
    mp.setenv("APPDIR", str(appdir))
    try:
        resolved = find_examples_root()
        assert resolved == appdir / "usr" / "share" / "estisketch" / "examples"
        discovered = discover_sample_projects()
        assert any(s.sample_id == "demo_houses/showcase" for s in discovered)
    finally:
        if hasattr(mp, "undo"):
            mp.undo()


def test_sample_projects_dialog_filter_and_open() -> None:
    """SampleProjectsDialog filters showcase plans and invokes open callback."""
    import gi

    gi.require_version("Gtk", "4.0")
    from gi.repository import Gtk
    from EstiSketch.Dialogs.sample_projects_dialog import SampleProjectsDialog

    win = Gtk.Window()
    opened: list[str] = []
    dlg = SampleProjectsDialog(win, on_open_sample=lambda sid: opened.append(sid))
    assert len(dlg._row_samples) >= 8

    dlg.search_entry.set_text("spiral")
    dlg._populate()
    visible_ids = {s.sample_id for s in dlg._row_samples.values()}
    assert "demo_houses/three_story_spiral_tower" in visible_ids
    dlg.open_btn.emit("clicked")
    assert opened == ["demo_houses/three_story_spiral_tower"]
    win.close()
