//! Pure-Rust architectural 3D data structures, procedural meshers, and glTF 2.0 export.
//!
//! All world coordinates use **meters** in a right-handed **Z-up** coordinate
//! system matching `SceneIR` schema version 1.

pub mod assets;
pub mod bvh;
pub mod cabinets;
pub mod camera;
pub(crate) mod electrical_fixtures;
pub mod engine;
pub mod fixtures;
pub mod glb_export;
pub(crate) mod hvac_fixtures;
pub mod materials;
pub mod mesh;
pub mod mesher;
pub mod obj_export;
pub mod openings;
pub mod picking;
pub mod procedural;
pub mod scene_ir;
pub mod sinks;

pub use assets::{
    compute_asset_mesh_hash, compute_asset_silhouette_2d, compute_asset_symbol_2d,
    convert_3d_asset_to_glb, convert_3d_asset_to_glb_with_options, inspect_3d_asset_file,
    inspect_3d_asset_with_options, inspect_loaded_asset, load_3d_asset, load_3d_asset_with_options,
    load_glb_asset, load_gltf_file, load_obj_bytes, parse_glb_bytes, AssetImportOptions,
    AssetInspection, AssetLibrary, AssetMaterialSlotInfo, LoadedGlbAsset,
};
pub use bvh::{
    benchmark_scene_bvh, build_glb_asset_bvhs, Aabb, BvhBenchmarkReport, BvhInstance, BvhNode,
    BvhStats, InstanceHit, InstanceTlas, InterpolatedHit, LinearBvh, MeshBvh, Ray, SceneBvh,
    SceneHit, ScenePartMeta, TriangleHit,
};
pub use camera::{
    sun_direction_from_compass, sun_direction_from_time, Camera3D, CameraMode, CameraPreset,
    CameraState,
};
pub use engine::{SceneState, SceneSummary};
pub use glb_export::{
    export_loaded_asset_to_glb, export_scene_mesh_to_glb, export_scene_mesh_to_glb_with_textures,
    write_glb_file, write_glb_file_with_textures, EncodedImage,
};
pub use mesh::{
    extract_point_lights, BuiltSceneMesh, ExtractedPointLight, LevelBounds, LightPortal,
    MaterialDef, MaterialKey, MaterialStyle, MeshBuilder, MeshPart, MeshStats, PartFlags,
    PbrMaterialParams, Vertex,
};
pub use mesher::{build_scene_mesh, build_scene_mesh_with_assets};
pub use obj_export::{build_obj_and_mtl, write_obj_file};
pub use openings::extract_opening_portal;
pub use picking::{is_part_visible, PickFilter, PickHit, ScenePicker, SectionPlane};
pub use procedural::{evaluate_ground_macro_modulation, evaluate_procedural_srgb};
pub use scene_ir::{
    CustomAssetIR, FixtureIR, FooterIR, GableInfillIR, LevelIR, MaterialOverrideIR, OpeningCutIR,
    OpeningIR, RimBandIR, RoofFacetIR, RoofIR, RoomIR, SceneDeltaIR, SceneIR, StairIR, SunIR,
    WallIR, WallSegmentIR, SCENE_IR_SCHEMA_VERSION,
};
