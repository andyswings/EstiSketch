"""Headless tests for editable OBJ/MTL fixture import, PBR materials, .esk & 3D paint."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from EstiSketch import fixtures_catalog, native_3d, project_io
from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.View3D.editor import Editor3DController
from EstiSketch.components import CustomAsset, Fixture, Layer, Level, Wall
from EstiSketch.material_library import (
    BUILTIN_MATERIALS,
    decode_texture_rgba,
    import_mtl_library,
    import_pbr_folder,
    import_texture_material,
    resolve_material_override,
)
from EstiSketch.scene_ir import (
    INCH_TO_M,
    LevelIR,
    SCENE_IR_SCHEMA_VERSION,
    SceneIR,
    build_scene_ir_from_canvas,
)


class _DummyCanvas(CanvasStateMixin):
    def __init__(self) -> None:
        self.levels = [Level(id="level_0", name="First Floor")]
        self.active_level_id = "level_0"
        self.layers = [Layer(id="layer_0", name="Floor 1", level_id="level_0")]
        self.active_layer_id = "layer_0"
        self.wall_sets: list[list[Wall]] = []
        self.walls: list[Wall] = []
        self.current_wall = None
        self.drawing_wall = False
        self.rooms: list[object] = []
        self.current_room_points: list[tuple[float, float]] = []
        self.floor_openings: list[object] = []
        self.current_opening_points: list[tuple[float, float]] = []
        self.doors: list[object] = []
        self.windows: list[object] = []
        self.fixtures: list[Fixture] = []
        self.roofs: list[object] = []
        self.roof_lines: list[object] = []
        self.stairs: list[object] = []
        self.railings: list[object] = []
        self.columns: list[object] = []
        self.beams: list[object] = []
        self.custom_assets: list[CustomAsset] = []
        self.overrides_3d: dict[str, dict[str, object]] = {}
        self.views_3d: dict[str, object] = {}
        self.blender_sync_state: dict[str, object] = {}
        self.blueprints: list[object] = []
        self.texts: list[object] = []
        self.dimensions: list[object] = []
        self.dimension_chains: list[object] = []
        self.leader_callouts: list[object] = []
        self.circles: list[object] = []
        self.arcs: list[object] = []
        self.polylines: list[object] = []
        self.polyline_sets: list[list[object]] = []
        self.groups: list[object] = []
        self.selected_items: list[object] = []
        self.pixels_per_inch = 2.0
        self.offset_x = 0.0
        self.offset_y = 0.0
        self.zoom = 1.0
        self.default_wall_type = "framed"
        self.default_wall_width = 5.5
        self.default_wall_height = 96.0
        self.roof_overhang = 12.0
        self.cut_lower_ceiling_under_stairs = True
        self.north_angle = 0.0
        self.ghost_level_id = ""
        self.ghost_opacity = 0.25
        self.config = SimpleNamespace(
            UNDO_REDO_LIMIT=50,
            PIXELS_PER_INCH=2.0,
            SHOW_DESIGN=True,
            SHOW_GRID=True,
            SNAP_ENABLED=True,
        )
        self.undo_stack: list[dict[str, object]] = []
        self.redo_stack: list[dict[str, object]] = []
        self.emitted_signals: list[str] = []

    def emit(self, signal_name: str, *_args: object) -> None:
        self.emitted_signals.append(signal_name)

    def queue_draw(self) -> None:
        pass

    def get_active_layer(self) -> Layer:
        return self.layers[0]

    def rebuild_groups_index(self) -> None:
        pass


def _write_temp_png(
    path: Path, rgba: tuple[int, int, int, int] = (180, 90, 45, 255)
) -> None:
    raw = bytes(rgba) * (4 * 4)
    native_3d.write_rgba_png(path, 4, 4, raw)


def _write_multi_material_obj(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    tex = folder / "wood_grain.png"
    _write_temp_png(tex, (140, 92, 52, 255))

    mtl = folder / "accent_chair.mtl"
    mtl.write_text(
        "\n".join(
            [
                "newmtl WoodFrame",
                "Kd 0.55 0.35 0.20",
                "Pr 0.45",
                "Pm 0.0",
                f"map_Kd {tex.name}",
                "",
                "newmtl BrassLeg",
                "Kd 0.80 0.65 0.25",
                "Ns 120.0",
                "Pm 0.90",
                "",
            ]
        ),
        encoding="utf-8",
    )

    obj = folder / "accent_chair.obj"
    obj.write_text(
        "\n".join(
            [
                f"mtllib {mtl.name}",
                "v -0.4 -0.4 0.0",
                "v  0.4 -0.4 0.0",
                "v  0.4  0.4 0.0",
                "v -0.4  0.4 0.0",
                "v -0.4 -0.4 0.8",
                "v  0.4 -0.4 0.8",
                "v  0.4  0.4 0.8",
                "v -0.4  0.4 0.8",
                "usemtl WoodFrame",
                "f 1 2 6 5",
                "f 2 3 7 6",
                "usemtl BrassLeg",
                "f 3 4 8 7",
                "f 4 1 5 8",
                "f 5 6 7 8",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return obj


def test_builtin_pbr_materials_and_imports(tmp_path: Path) -> None:
    """Built-in presets and image/folder/.mtl importers work cleanly headlessly."""
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    assert len(BUILTIN_MATERIALS) >= 24

    tex_src = tmp_path / "oak_sample.png"
    _write_temp_png(tex_src, (195, 145, 95, 255))

    p_img = import_texture_material(
        tex_src,
        name="Custom Oak Swatch",
        style="wood_fine",
        roughness=0.42,
        config_dir=tmp_path,
    )
    assert p_img.id == "custom_oak_swatch"
    assert Path(p_img.albedo_texture_path).is_file()

    w, h, rgba = decode_texture_rgba(p_img.albedo_texture_path)
    assert (w, h) == (4, 4)
    assert len(rgba) == 4 * 4 * 4

    pbr_dir = tmp_path / "Walnut_Plank_PBR"
    pbr_dir.mkdir()
    _write_temp_png(pbr_dir / "walnut_diff.png", (110, 72, 42, 255))
    p_folder = import_pbr_folder(pbr_dir, config_dir=tmp_path)
    assert p_folder.style == "wood_fine"
    assert Path(p_folder.albedo_texture_path).is_file()

    mtl_path = tmp_path / "library.mtl"
    mtl_path.write_text(
        "newmtl MatteSage\nKd 0.45 0.56 0.48\nPr 0.65\n"
        "newmtl DarkBronze\nKd 0.25 0.22 0.18\nPm 0.88\n",
        encoding="utf-8",
    )
    mtl_presets = import_mtl_library(mtl_path, config_dir=tmp_path)
    assert len(mtl_presets) == 2
    assert any(m.style == "brushed_metal" for m in mtl_presets)

    resolved, tex_path = resolve_material_override(
        {"preset": p_img.id},
        config_dir=tmp_path,
    )
    assert resolved["style"] == "wood_fine"
    assert resolved["texture_id"] == f"mat_{p_img.id}"
    assert tex_path == p_img.albedo_texture_path


def test_obj_multi_material_import_catalog_registration_and_editability(
    tmp_path: Path,
) -> None:
    """Multi-material OBJ import preserves slots, 2D polylines, and edits per-slot in 3D."""
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    obj_path = _write_multi_material_obj(tmp_path / "src_model")
    insp = native_3d.inspect_3d_asset_with_options(
        obj_path,
        unit_scale=1.0,
        z_up_input=True,
        rotate_z_deg=0.0,
    )
    assert len(insp.material_slots) == 2
    slot_names = {s.name for s in insp.material_slots}
    assert "WoodFrame" in slot_names and "BrassLeg" in slot_names
    assert len(insp.symbol_2d_outer) >= 1

    sym_key = fixtures_catalog.import_user_fixture_asset(
        obj_path,
        label="Studio Lounge Chair",
        category="living_furniture",
        unit_scale=1.0,
        z_up_input=True,
        aspect_lock=True,
        slot_presets={"WoodFrame": {"preset": "walnut"}},
        config_dir=tmp_path,
    )
    try:
        assert sym_key in fixtures_catalog.FIXTURE_CATALOG
        spec = fixtures_catalog.FIXTURE_CATALOG[sym_key]
        assert spec["source_type"] == "user"
        assert "WoodFrame" in spec["recolor_slots"]
        assert "BrassLeg" in spec["recolor_slots"]
        assert Path(spec["glb_abs_path"]).is_file()

        fx = Fixture(
            symbol_type=sym_key,
            x=100.0,
            y=100.0,
            width=float(spec["width"]),
            depth=float(spec["depth"]),
            height=float(spec["height"]),
            material_overrides={
                "BrassLeg": {"preset": "brushed_brass"},
            },
        )
        canvas = _DummyCanvas()
        canvas.fixtures = [fx]
        scene = build_scene_ir_from_canvas(canvas)

        session = native_3d.create_native_session()
        user_root = tmp_path / "assets_3d" / "user"
        session.add_asset_root(str(user_root))
        tex_img = tmp_path / "swatch.png"
        _write_temp_png(tex_img, (210, 180, 140, 255))
        w, h, rgba = decode_texture_rgba(tex_img)
        session.register_texture_rgba("mat_custom_swatch", w, h, rgba)
        session.load_scene(scene.to_json())
        stats = native_3d.scene_mesh_stats(scene)
        assert stats["triangle_count"] > 0
    finally:
        fixtures_catalog.reload_fixture_catalog()


def test_xml_and_esk_round_trip_preserves_overrides_and_user_fixtures(
    tmp_path: Path,
) -> None:
    """XML and .esk archives preserve ``material_overrides``, custom GLB, and textures."""
    if not native_3d.is_native_3d_available():
        pytest.skip(f"_native_3d not built: {native_3d.native_3d_load_error()}")

    tex_src = tmp_path / "boucle_sample.png"
    _write_temp_png(tex_src, (230, 224, 212, 255))
    preset = import_texture_material(
        tex_src,
        name="Ivory Boucle",
        style="fabric_woven",
        config_dir=tmp_path,
    )

    obj_path = _write_multi_material_obj(tmp_path / "src_obj")
    sym_key = fixtures_catalog.import_user_fixture_asset(
        obj_path,
        label="Bespoke Chair",
        category="living_furniture",
        unit_scale=1.0,
        z_up_input=True,
        config_dir=tmp_path,
    )
    try:
        spec = fixtures_catalog.FIXTURE_CATALOG[sym_key]
        fx = Fixture(
            symbol_type=sym_key,
            x=80.0,
            y=90.0,
            width=float(spec["width"]),
            depth=float(spec["depth"]),
            height=float(spec["height"]),
            custom_glb_path=str(spec["glb_abs_path"]),
            material_overrides={
                "WoodFrame": {
                    "preset": preset.id,
                    "color": list(preset.color_rgb),
                    "roughness": preset.roughness,
                    "metallic": preset.metallic,
                    "style": preset.style,
                    "texture_path": preset.albedo_texture_path,
                    "texture_id": f"mat_{preset.id}",
                },
                "BrassLeg": {
                    "color": [0.78, 0.62, 0.25],
                    "roughness": 0.22,
                    "metallic": 0.9,
                },
            },
        )

        src_canvas = _DummyCanvas()
        src_canvas.fixtures = [fx]

        # 1. XML round-trip
        xml_path = tmp_path / "plan.xml"
        project_io.save_project(src_canvas, 1280, 720, str(xml_path))
        xml_canvas = _DummyCanvas()
        project_io.open_project(xml_canvas, str(xml_path))
        loaded_fx = xml_canvas.fixtures[0]
        assert loaded_fx.custom_glb_path == str(spec["glb_abs_path"])
        assert loaded_fx.material_overrides["BrassLeg"]["metallic"] == pytest.approx(0.9)

        # 2. .esk round-trip (bundles user GLB & material texture)
        esk_path = tmp_path / "project.esk"
        project_io.save_project(src_canvas, 1280, 720, str(esk_path))
        esk_canvas = _DummyCanvas()
        project_io.open_project(esk_canvas, str(esk_path))
        esk_fx = esk_canvas.fixtures[0]
        assert esk_fx.material_overrides["BrassLeg"]["roughness"] == pytest.approx(0.22)
        unpacked_dir = Path(str(getattr(esk_canvas, "_esk_user_fixtures_dir", "")))
        assert unpacked_dir.is_dir()
        assert (unpacked_dir / "manifest.json").is_file()
    finally:
        fixtures_catalog.reload_fixture_catalog()


def test_editor_3d_per_slot_fixture_paint_and_eyedropper() -> None:
    """3D Paint Brush applies PBR presets per sub_part and Alt+Click samples them back."""
    fx = Fixture(symbol_type="base_cabinet", x=48.0, y=48.0)
    canvas = _DummyCanvas()
    canvas.fixtures = [fx]
    ctrl = Editor3DController()
    ctrl.set_tool("paint")
    ctrl.brush.fixture_material_preset = "walnut"

    hit_doors = native_3d.PickHit(
        entity_id=fx.identifier,
        entity_kind="fixture",
        sub_part="Doors",
        world_pos_m=(0.0, 0.0, 0.5),
        normal=(0.0, -1.0, 0.0),
        distance_m=2.0,
    )
    res_paint = ctrl.handle_click(canvas, hit_doors)
    assert res_paint.handled and res_paint.mutated
    assert fx.material_overrides["Doors"]["preset"] == "walnut"
    assert "Body" not in fx.material_overrides

    # Switch brush, then Alt+Click to sample "Doors" preset back
    ctrl.brush.fixture_material_preset = ""
    res_sample = ctrl.handle_click(canvas, hit_doors, shift=False, alt=True)
    assert res_sample.handled and res_sample.brush_sampled
    assert ctrl.brush.fixture_material_preset == "walnut"

    scene = SceneIR(
        schema_version=SCENE_IR_SCHEMA_VERSION,
        levels=[
            LevelIR(
                id="lvl_0",
                name="Level 1",
                elevation_m=0.0,
                height_m=2.4384,
                floor_thickness_m=0.254,
            )
        ],
        fixtures=[],
    )
    assert INCH_TO_M > 0.0 and len(scene.levels) == 1


def test_all_catalog_fixture_recolor_slots_match_emitted_parts(tmp_path: Path) -> None:
    """Every catalog fixture's UI/manifest recolor slots must match an emitted part or material."""
    import json
    import struct

    from EstiSketch import native_3d
    from EstiSketch.fixtures_catalog import FIXTURE_CATALOG
    from EstiSketch.scene_ir.schema import FixtureIR, LevelIR, SceneIR

    session = native_3d.create_native_session()
    unmatched: dict[str, list[str]] = {}
    for sym, spec in sorted(FIXTURE_CATALOG.items()):
        slots = [str(s).strip() for s in (spec.get("recolor_slots") or []) if str(s).strip()]
        if spec.get("has_countertop"):
            ct_slot = (
                "CornerCountertop"
                if "corner" in sym.lower() and "cabinet" in sym.lower()
                else "RunCountertop"
            )
            if ct_slot not in slots:
                slots.append(ct_slot)
        ir = SceneIR(
            plan_center_in=(0.0, 0.0),
            levels=[
                LevelIR(
                    id="lvl_0",
                    name="Level 1",
                    elevation_m=0.0,
                    height_m=2.4384,
                    floor_thickness_m=0.254,
                )
            ],
            fixtures=[
                FixtureIR(
                    id="fx_audit",
                    level_id="lvl_0",
                    symbol_type=sym,
                    category=str(spec.get("category") or ""),
                    loc_m=(0.0, 0.0, 0.0),
                    rot_z_rad=0.0,
                    width_m=float(spec.get("width", 24.0)) * INCH_TO_M,
                    depth_m=float(spec.get("depth", 24.0)) * INCH_TO_M,
                    height_m=float(spec.get("height", 30.0)) * INCH_TO_M,
                    has_countertop=bool(spec.get("has_countertop", False)),
                    countertop_overhang_m=0.038,
                    countertop_thickness_m=0.038,
                    countertop_material="quartz",
                    has_backsplash=False,
                )
            ],
        )
        session.load_scene(ir.to_json())
        glb_path = tmp_path / "audit.glb"
        session.export_glb(str(glb_path))
        raw = glb_path.read_bytes()
        chunk_len = struct.unpack_from("<I", raw, 12)[0]
        gltf = json.loads(raw[20:20 + chunk_len].decode("utf-8"))

        emitted_keys: set[str] = set()
        for node in gltf.get("nodes", []):
            if "mesh" not in node:
                continue
            name = str(node.get("name") or "")
            sub = name[len("fx_audit_"):] if name.startswith("fx_audit_") else name
            emitted_keys.add(sub.lower())
            mat_idx = gltf["meshes"][node["mesh"]]["primitives"][0].get("material")
            if mat_idx is not None:
                emitted_keys.add(str(gltf["materials"][mat_idx].get("name") or "").lower())

        missing = [sl for sl in slots if sl.lower() not in emitted_keys]
        if missing:
            unmatched[sym] = missing

    assert not unmatched, f"Catalog fixtures with unmatched recolor_slots: {unmatched}"
