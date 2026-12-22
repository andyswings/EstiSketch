"""Headless tests for host EstiSketch 3D FramingMemberIR, ghost_shell, and plugin hook."""
from __future__ import annotations

import json

from EstiSketch import native_3d
from EstiSketch.plugins import FramingViewProviderSpec, PluginContext
from EstiSketch.scene_ir import (
    FramingMemberIR,
    LevelIR,
    SceneIR,
    diff_scene_ir,
)


def _sample_framing_members() -> list[FramingMemberIR]:
    return [
        FramingMemberIR(
            id="fm:stud_1",
            level_id="lvl_1",
            system="wall",
            role="stud",
            label="2x4 Field Stud (8.0')",
            start_m=(0.0, 0.0, 0.0),
            end_m=(0.0, 0.0, 2.35),
            width_m=0.0381,
            depth_m=0.0889,
            roll_rad=0.0,
            shape="box",
            material="spf",
        ),
        FramingMemberIR(
            id="fm:pad_1",
            level_id="lvl_1",
            system="foundation",
            role="footing_pad",
            label='18" Concrete Pad (0.5\')',
            start_m=(0.0, 0.0, -1.2),
            end_m=(0.0, 0.0, -1.05),
            width_m=0.4572,
            depth_m=0.4572,
            shape="cylinder",
            material="concrete",
            color=(0.55, 0.58, 0.62),
        ),
    ]


def test_framing_member_scene_ir_roundtrip_and_diff() -> None:
    lvl = LevelIR(
        id="lvl_1",
        name="Main",
        elevation_m=0.0,
        height_m=2.44,
        floor_thickness_m=0.25,
    )
    members = _sample_framing_members()
    s1 = SceneIR(levels=[lvl], framing_members=members[:1])
    s2 = SceneIR(levels=[lvl], framing_members=members)

    parsed = json.loads(s2.to_json())
    assert len(parsed["framing_members"]) == 2
    assert parsed["framing_members"][1]["shape"] == "cylinder"

    delta_add = diff_scene_ir(s1, s2)
    assert [m.id for m in delta_add.framing_members] == ["fm:pad_1"]
    assert delta_add.removed_ids == []

    delta_rm = diff_scene_ir(s2, s1)
    assert delta_rm.removed_ids == ["fm:pad_1"]


def test_native_3d_meshes_framing_members_and_ghost_shell() -> None:
    assert native_3d.is_native_3d_available()
    scene = SceneIR(
        levels=[
            LevelIR(
                id="lvl_1",
                name="Main",
                elevation_m=0.0,
                height_m=2.44,
                floor_thickness_m=0.25,
            )
        ],
        framing_members=_sample_framing_members(),
    )
    summary = native_3d.summarize_scene_ir(scene)
    assert summary["framing_member_count"] == 2
    assert summary["total_entities"] == 2

    stats = native_3d.scene_mesh_stats(scene)
    assert stats["part_count"] == 2
    assert int(stats["triangle_count"]) > 12  # type: ignore[arg-type]

    session = native_3d.create_native_session()
    session.set_ghost_shell(True)
    session.set_ghost_shell(False)


def test_plugin_context_framing_provider_priority() -> None:
    ctx = PluginContext()
    assert ctx.active_framing_provider() is None

    low = FramingViewProviderSpec(
        provider_id="low",
        build_members=lambda _c, _s, _o: {},
        get_construction_type=lambda _c: "stick_frame",
        set_construction_type=lambda _c, _m: None,
        priority=10,
    )
    high = FramingViewProviderSpec(
        provider_id="high",
        build_members=lambda _c, _s, _o: {},
        get_construction_type=lambda _c: "post_frame",
        set_construction_type=lambda _c, _m: None,
        priority=100,
    )
    ctx.register_framing_provider(low)
    ctx.register_framing_provider(high)
    active = ctx.active_framing_provider()
    assert active is not None and active.provider_id == "high"
    assert active.get_roof_framing_method is None
    assert active.get_post_footing_type is None
    assert active.post_footing_choices == ()


def test_framing_provider_optional_roof_and_footing_hooks() -> None:
    state = {"roof": "truss", "footing": "Direct-Burial (Concrete Pad)"}
    choices = (
        "Direct-Burial (Concrete Pad)",
        "Concrete Pier + Bracket",
        "Precast Perma-Column",
        "Concrete Slab (Post Brackets)",
    )
    spec = FramingViewProviderSpec(
        provider_id="pro",
        build_members=lambda _c, _s, _o: {},
        get_construction_type=lambda _c: "post_frame",
        set_construction_type=lambda _c, _m: None,
        get_roof_framing_method=lambda _c: state["roof"],
        set_roof_framing_method=lambda _c, m: state.__setitem__("roof", m),
        get_post_footing_type=lambda _c: state["footing"],
        set_post_footing_type=lambda _c, f: state.__setitem__("footing", f),
        post_footing_choices=choices,
    )
    assert spec.get_roof_framing_method is not None
    assert spec.set_roof_framing_method is not None
    assert spec.get_post_footing_type is not None
    assert spec.set_post_footing_type is not None
    spec.set_roof_framing_method(None, "stick")
    spec.set_post_footing_type(None, "Concrete Slab (Post Brackets)")
    assert spec.get_roof_framing_method(None) == "stick"
    assert spec.get_post_footing_type(None) == "Concrete Slab (Post Brackets)"
    assert spec.post_footing_choices == choices
    assert spec.on_edit_build_specs is None

    opened: list[bool] = []
    spec_with_cb = FramingViewProviderSpec(
        provider_id="pro",
        build_members=lambda _c, _s, _o: {},
        get_construction_type=lambda _c: "stick_frame",
        set_construction_type=lambda _c, _m: None,
        on_edit_build_specs=lambda: opened.append(True),
    )
    assert spec_with_cb.on_edit_build_specs is not None
    spec_with_cb.on_edit_build_specs()
    assert opened == [True]
