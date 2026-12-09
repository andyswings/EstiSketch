"""Headless unit tests for Help Center content/search and bundled Sample Projects."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from EstiSketch import config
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
        if tutorial.recommended_sample_id:
            assert find_sample_by_id(tutorial.recommended_sample_id) is not None


def test_help_search_relevance_and_edge_cases() -> None:
    assert search_help("") == []
    assert search_help("   ") == []
    assert search_help("zzzzqxj_nonexistent_token") == []

    for query in ("curved wall", "blender", "walkthrough", "Ctrl+Z", "kitchen"):
        results = search_help(query)
        assert results, f"Expected search hits for {query!r}"
        scores = [r.score for r in results]
        assert scores == sorted(scores, reverse=True)


def test_discover_and_group_built_in_samples() -> None:
    samples = discover_sample_projects()
    assert len(samples) >= 10

    grouped = group_samples_by_category(samples)
    categories = list(grouped.keys())
    assert categories[:2] == ["Demo Houses", "Bathroom Remodel Options"]
    assert len(grouped["Demo Houses"]) >= 3
    assert len(grouped["Bathroom Remodel Options"]) == 7

    discovered_ids = {s.sample_id for s in samples}
    for expected_id in (
        "demo_houses/house1_gable_2bed_1_5bath_1200sqft",
        "demo_houses/house2_two_story_3bed_2bath_garage_1800sqft",
        "demo_houses/house3_l_shape_2bed_2bath_office_1500sqft",
        "bathroom_remodel/00_existing_bathroom",
        "bathroom_remodel/01_option1_dry_window_open",
        "bathroom_remodel/02_option2_partitioned_spa_shower",
        "bathroom_remodel/03_option3_bcd_shower_linen_wall",
        "bathroom_remodel/04_option4_cd_vanity_bcd_shower",
        "bathroom_remodel/05_option5_de_vanity_bcd_shower",
        "bathroom_remodel/06_option6_bc_vanity_cde_shower",
    ):
        assert expected_id in discovered_ids

    for sample in samples:
        assert sample.path.is_file()
        assert sample.path.suffix.lower() in (".xml", ".esk")
        assert find_sample_by_id(sample.sample_id) == sample

    assert find_sample_by_id("") is None
    assert find_sample_by_id("demo_houses/does_not_exist") is None


def test_sample_project_loads_into_canvas() -> None:
    sample = find_sample_by_id("demo_houses/house1_gable_2bed_1_5bath_1200sqft")
    assert sample is not None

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
