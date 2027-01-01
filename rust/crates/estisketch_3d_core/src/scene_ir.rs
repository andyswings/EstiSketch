use std::collections::HashMap;

use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::mesh::{MaterialDef, MaterialStyle};

pub const SCENE_IR_SCHEMA_VERSION: u32 = 1;

pub type Point2D = [f64; 2];
pub type Point3D = [f64; 3];
pub type RgbColor = [f64; 3];

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize, Default)]
pub struct SunIR {
    #[serde(default)]
    pub north_angle_deg: f64,
    #[serde(default = "default_azimuth")]
    pub azimuth_deg: f64,
    #[serde(default = "default_elevation")]
    pub elevation_deg: f64,
}

fn default_azimuth() -> f64 {
    145.0
}

fn default_elevation() -> f64 {
    48.0
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct LevelIR {
    pub id: String,
    pub name: String,
    pub elevation_m: f64,
    pub height_m: f64,
    pub floor_thickness_m: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OpeningCutIR {
    pub opening_id: String,
    pub x0_m: f64,
    pub x1_m: f64,
    pub z0_m: f64,
    pub z1_m: f64,
}

fn default_colonial() -> String {
    "colonial".to_string()
}

fn default_none() -> String {
    "none".to_string()
}

fn default_full() -> String {
    "full".to_string()
}

fn default_standard() -> String {
    "standard".to_string()
}

fn default_one_f64() -> f64 {
    1.0
}

fn default_stud_spacing_m() -> f64 {
    0.4064
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct WallSegmentIR {
    pub seg_index: usize,
    pub start_m: Point2D,
    pub end_m: Point2D,
    pub thickness_m: f64,
    pub height_start_m: f64,
    pub height_end_m: f64,
    pub left_angle_rad: f64,
    pub right_angle_rad: f64,
    pub exterior: bool,
    pub left_finish: String,
    pub right_finish: String,
    #[serde(default)]
    pub left_color: Option<RgbColor>,
    #[serde(default)]
    pub right_color: Option<RgbColor>,
    #[serde(default)]
    pub left_baseboard: bool,
    #[serde(default)]
    pub right_baseboard: bool,
    #[serde(default = "default_colonial")]
    pub baseboard_profile: String,
    #[serde(default = "default_none")]
    pub left_crown: String,
    #[serde(default = "default_none")]
    pub right_crown: String,
    #[serde(default = "default_none")]
    pub left_chair_rail: String,
    #[serde(default = "default_none")]
    pub right_chair_rail: String,
    #[serde(default)]
    pub trim_color: Option<RgbColor>,
    #[serde(default = "default_none")]
    pub left_tile_pattern: String,
    #[serde(default = "default_none")]
    pub right_tile_pattern: String,
    #[serde(default = "default_full")]
    pub left_tile_zone: String,
    #[serde(default = "default_full")]
    pub right_tile_zone: String,
    #[serde(default = "default_one_f64")]
    pub left_tile_scale: f64,
    #[serde(default = "default_one_f64")]
    pub right_tile_scale: f64,
    #[serde(default)]
    pub left_tile_color: Option<RgbColor>,
    #[serde(default)]
    pub right_tile_color: Option<RgbColor>,
    #[serde(default = "default_stud_spacing_m")]
    pub stud_spacing_m: f64,
    #[serde(default)]
    pub opening_cuts: Vec<OpeningCutIR>,
}

impl Default for WallSegmentIR {
    fn default() -> Self {
        Self {
            seg_index: 0,
            start_m: [0.0, 0.0],
            end_m: [1.0, 0.0],
            thickness_m: 0.14,
            height_start_m: 2.4384,
            height_end_m: 2.4384,
            left_angle_rad: 0.0,
            right_angle_rad: 0.0,
            exterior: false,
            left_finish: "Drywall".to_string(),
            right_finish: "Drywall".to_string(),
            left_color: None,
            right_color: None,
            left_baseboard: false,
            right_baseboard: false,
            baseboard_profile: default_colonial(),
            left_crown: default_none(),
            right_crown: default_none(),
            left_chair_rail: default_none(),
            right_chair_rail: default_none(),
            trim_color: None,
            left_tile_pattern: default_none(),
            right_tile_pattern: default_none(),
            left_tile_zone: default_full(),
            right_tile_zone: default_full(),
            left_tile_scale: 1.0,
            right_tile_scale: 1.0,
            left_tile_color: None,
            right_tile_color: None,
            stud_spacing_m: default_stud_spacing_m(),
            opening_cuts: Vec::new(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct WallIR {
    pub id: String,
    pub level_id: String,
    #[serde(default)]
    pub layer_id: String,
    #[serde(default = "default_true")]
    pub visible: bool,
    #[serde(default)]
    pub locked: bool,
    #[serde(default)]
    pub segments: Vec<WallSegmentIR>,
    #[serde(default)]
    pub custom_3d_override: Option<Value>,
}

fn default_true() -> bool {
    true
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct OpeningIR {
    pub id: String,
    pub kind: String,
    pub host_wall_id: String,
    pub host_seg_index: usize,
    pub x_local_m: f64,
    pub z_local_m: f64,
    pub width_m: f64,
    pub depth_m: f64,
    pub height_m: f64,
    pub style: String,
    #[serde(default)]
    pub swing: String,
    #[serde(default)]
    pub orientation: String,
    #[serde(default = "default_standard")]
    pub casing_profile: String,
    #[serde(default)]
    pub casing_color: Option<RgbColor>,
    #[serde(default)]
    pub panel_material: String,
}

impl Default for OpeningIR {
    fn default() -> Self {
        Self {
            id: String::new(),
            kind: "door".to_string(),
            host_wall_id: String::new(),
            host_seg_index: 0,
            x_local_m: 0.0,
            z_local_m: 0.0,
            width_m: 0.9144,
            depth_m: 0.14,
            height_m: 2.032,
            style: "single".to_string(),
            swing: String::new(),
            orientation: String::new(),
            casing_profile: default_standard(),
            casing_color: None,
            panel_material: String::new(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RoomIR {
    pub id: String,
    pub level_id: String,
    pub name: String,
    pub outer_m: Vec<Point2D>,
    /// Optional expanded floor-slab footprint (meters) closing under adjacent walls
    /// while keeping `outer_m` as the net interior room polygon for ceilings and area.
    #[serde(default)]
    pub floor_outer_m: Vec<Point2D>,
    #[serde(default)]
    pub floor_holes_m: Vec<Vec<Point2D>>,
    #[serde(default)]
    pub ceiling_holes_m: Vec<Vec<Point2D>>,
    /// Optional pitched/sloped ceiling facet polygons in 3D world meters (Z-up).
    #[serde(default)]
    pub ceiling_facets_m: Vec<Vec<Point3D>>,
    pub z_top_m: f64,
    pub thickness_m: f64,
    pub ceiling_z_m: f64,
    #[serde(default)]
    pub floor_pattern: String,
    #[serde(default)]
    pub pattern_rotation_deg: f64,
    #[serde(default = "default_one")]
    pub pattern_scale: f64,
    #[serde(default)]
    pub ceiling_pattern: String,
    #[serde(default)]
    pub ceiling_pattern_rotation_deg: f64,
    #[serde(default = "default_one")]
    pub ceiling_pattern_scale: f64,
    #[serde(default)]
    pub ceiling_color: Option<RgbColor>,
    #[serde(default)]
    pub guardrail_paths_m: Vec<Vec<Point3D>>,
    #[serde(default = "default_guardrail_height_m")]
    pub guardrail_height_m: f64,
    #[serde(default)]
    pub ceiling_slab_top_m: f64,
    #[serde(default)]
    pub ceiling_tray_inner_m: Vec<Point2D>,
    #[serde(default)]
    pub ceiling_gable_walls_m: Vec<Vec<Point3D>>,
}

fn default_one() -> f64 {
    1.0
}

fn default_guardrail_height_m() -> f64 {
    0.9144
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RoofFacetIR {
    pub vertices_m: Vec<Point3D>,
    pub pitch_rise: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct GableInfillIR {
    pub p_start_m: Point2D,
    pub p_end_m: Point2D,
    pub p_peak_m: Point2D,
    pub z_base_m: f64,
    #[serde(default)]
    pub z_end_m: Option<f64>,
    pub z_peak_m: f64,
    pub thickness_m: f64,
    pub finish: String,
    #[serde(default)]
    pub level_id: String,
    #[serde(default)]
    pub color: Option<RgbColor>,
    #[serde(default)]
    pub left_finish: String,
    #[serde(default)]
    pub right_finish: String,
    #[serde(default)]
    pub left_color: Option<RgbColor>,
    #[serde(default)]
    pub right_color: Option<RgbColor>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RoofIR {
    pub id: String,
    pub level_id: String,
    pub material: String,
    pub thickness_m: f64,
    #[serde(default)]
    pub facets: Vec<RoofFacetIR>,
    #[serde(default)]
    pub gable_infills: Vec<GableInfillIR>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FooterIR {
    pub id: String,
    pub level_id: String,
    pub footprint_m: Vec<Point2D>,
    pub z_top_m: f64,
    pub depth_m: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RimBandIR {
    pub id: String,
    pub level_id: String,
    pub footprint_m: Vec<Point2D>,
    pub z_bottom_m: f64,
    pub height_m: f64,
    #[serde(default)]
    pub finish: String,
    #[serde(default)]
    pub color: Option<RgbColor>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct StairIR {
    pub id: String,
    pub level_id: String,
    pub stair_type: String,
    pub loc_m: Point3D,
    pub rot_z_rad: f64,
    pub width_m: f64,
    pub total_rise_m: f64,
    pub num_steps: i32,
    pub tread_depth_m: f64,
    pub total_run_m: f64,
    pub turn_direction: String,
    pub landing_depth_m: f64,
    pub steps_before_landing: i32,
    pub winder_count: i32,
    pub inner_radius_m: f64,
    pub rotation_degrees: f64,
    pub has_left_rail: bool,
    pub has_right_rail: bool,
    pub rail_height_m: f64,
    #[serde(default)]
    pub railing_paths_m: Vec<Vec<Point3D>>,
}

/// Per-slot PBR material override applied to a placed fixture's sub-parts or material slots.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct MaterialOverrideIR {
    #[serde(default)]
    pub color: Option<RgbColor>,
    #[serde(default)]
    pub roughness: Option<f64>,
    #[serde(default)]
    pub metallic: Option<f64>,
    #[serde(default)]
    pub style: Option<String>,
    #[serde(default)]
    pub pattern_scale: Option<f64>,
    #[serde(default)]
    pub texture_id: Option<String>,
}

/// Custom tile shower configuration passed from Python (meters).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct ShowerSpecsIR {
    pub tiled_walls: u8,
    pub tile_height_m: f64,
    pub tile_ceiling: bool,
    pub pan_type: String,
    pub waterproofing_system: String,
    pub curb_type: String,
    pub drain_type: String,
    pub glass_enclosure: String,
    pub niche_count: u8,
    pub has_bench: bool,
    pub bench_width_m: f64,
    pub wall_tile_type: String,
    pub floor_tile_type: String,
}

impl Default for ShowerSpecsIR {
    fn default() -> Self {
        Self {
            tiled_walls: 3,
            tile_height_m: 2.1336,
            tile_ceiling: false,
            pan_type: "foam_kit".to_string(),
            waterproofing_system: "sheet_membrane".to_string(),
            curb_type: "curbed".to_string(),
            drain_type: "center".to_string(),
            glass_enclosure: "frameless_hinged".to_string(),
            niche_count: 1,
            has_bench: false,
            bench_width_m: 0.0,
            wall_tile_type: "porcelain".to_string(),
            floor_tile_type: "mosaic_porcelain".to_string(),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FixtureIR {
    pub id: String,
    pub level_id: String,
    pub symbol_type: String,
    #[serde(default)]
    pub category: String,
    pub loc_m: Point3D,
    pub rot_z_rad: f64,
    pub width_m: f64,
    pub depth_m: f64,
    pub height_m: f64,
    pub has_countertop: bool,
    pub countertop_overhang_m: f64,
    pub countertop_thickness_m: f64,
    pub countertop_material: String,
    pub has_backsplash: bool,
    #[serde(default)]
    pub fill_color: Option<RgbColor>,
    #[serde(default)]
    pub countertop_color: Option<RgbColor>,
    #[serde(default)]
    pub material_overrides: HashMap<String, MaterialOverrideIR>,
    #[serde(default)]
    pub custom_glb_path: Option<String>,
    #[serde(default)]
    pub shower_specs: Option<ShowerSpecsIR>,
}

/// Apply one [`MaterialOverrideIR`] in place onto a [`MaterialDef`].
pub fn apply_material_override(mat: &mut MaterialDef, ovr: &MaterialOverrideIR) {
    if let Some([r, g, b]) = ovr.color {
        mat.base_color = [
            (r as f32).clamp(0.0, 1.0),
            (g as f32).clamp(0.0, 1.0),
            (b as f32).clamp(0.0, 1.0),
            mat.base_color[3],
        ];
    }
    if let Some(rough) = ovr.roughness {
        mat.roughness = (rough as f32).clamp(0.04, 1.0);
    }
    if let Some(metal) = ovr.metallic {
        mat.metallic = (metal as f32).clamp(0.0, 1.0);
    }
    if let Some(ref style_str) = ovr.style {
        if let Some(parsed) = MaterialStyle::from_str_lossy(style_str) {
            mat.style = parsed;
            mat.transparent = parsed == MaterialStyle::Glass || mat.base_color[3] < 0.99;
            if parsed == MaterialStyle::Glass {
                mat.transmission = mat.transmission.max(0.85);
            } else if !mat.transparent {
                mat.transmission = 0.0;
            }
            // Clear prior baked image texture when switching to a procedural style without one.
            if ovr.texture_id.is_none() {
                mat.albedo_texture = None;
                mat.albedo_texture_is_tinted = false;
            }
        }
    }
    if let Some(scale) = ovr.pattern_scale {
        mat.pattern_scale = (scale as f32).clamp(0.05, 25.0);
    }
    if let Some(ref tex_id) = ovr.texture_id {
        let trimmed = tex_id.trim();
        if trimmed.is_empty() {
            mat.albedo_texture = None;
        } else {
            mat.albedo_texture = Some(trimmed.to_string());
        }
    }
}

/// Apply entries from `fx.material_overrides` matching `aliases` (in increasing priority order),
/// `mat.name`, or `"*"` onto `mat`.
pub fn apply_fixture_material_overrides_any(
    fx: &FixtureIR,
    aliases: &[&str],
    mat: &mut MaterialDef,
) {
    if fx.material_overrides.is_empty() {
        return;
    }
    let mat_name = mat.name.clone();
    if let Some(wild) = fx.material_overrides.get("*") {
        apply_material_override(mat, wild);
    }
    for alias in aliases {
        for (key, ovr) in &fx.material_overrides {
            if key != "*" && key.eq_ignore_ascii_case(alias) {
                apply_material_override(mat, ovr);
            }
        }
    }
    for (key, ovr) in &fx.material_overrides {
        if key == "*" || aliases.iter().any(|alias| key.eq_ignore_ascii_case(alias)) {
            continue;
        }
        if key.eq_ignore_ascii_case(&mat_name) {
            apply_material_override(mat, ovr);
        }
    }
}

/// Apply any matching entry from `fx.material_overrides` onto `mat` (by `sub_part`, `mat.name`, or `"*"`).
pub fn apply_fixture_material_overrides(fx: &FixtureIR, sub_part: &str, mat: &mut MaterialDef) {
    apply_fixture_material_overrides_any(fx, &[sub_part], mat);
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ColumnIR {
    pub id: String,
    pub level_id: String,
    pub shape: String,
    pub loc_m: Point3D,
    pub rot_z_rad: f64,
    pub width_m: f64,
    pub depth_m: f64,
    pub height_m: f64,
    pub material: String,
    #[serde(default)]
    pub color: Option<RgbColor>,
    #[serde(default)]
    pub has_base_trim: bool,
    #[serde(default)]
    pub has_capital: bool,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct BeamIR {
    pub id: String,
    pub level_id: String,
    pub start_m: Point2D,
    pub end_m: Point2D,
    pub width_m: f64,
    pub depth_m: f64,
    pub elevation_m: f64,
    pub beam_type: String,
    pub material: String,
    pub profile: String,
    #[serde(default)]
    pub cantilever_start_m: f64,
    #[serde(default)]
    pub cantilever_end_m: f64,
    #[serde(default)]
    pub color: Option<RgbColor>,
}

/// Standalone architectural guardrail/railing segment (meters).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RailingIR {
    pub id: String,
    pub level_id: String,
    pub start_m: Point2D,
    pub end_m: Point2D,
    pub height_m: f64,
    pub elevation_m: f64,
    pub rail_width_m: f64,
    pub post_size_m: f64,
    pub post_spacing_m: f64,
    pub baluster_spacing_m: f64,
    pub bottom_clearance_m: f64,
    pub style: String,
    pub material: String,
    #[serde(default = "default_true")]
    pub include_start_post: bool,
    #[serde(default = "default_true")]
    pub include_end_post: bool,
    #[serde(default)]
    pub color: Option<RgbColor>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct CustomAssetIR {
    pub id: String,
    pub path: String,
    pub loc_m: Point3D,
    pub rot_z_rad: f64,
    pub scale: Point3D,
}

fn default_box_shape() -> String {
    "box".to_string()
}

fn default_spf_material() -> String {
    "spf".to_string()
}

/// Generic oriented prism or cylinder framing member in meters (Z-up world space).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct FramingMemberIR {
    pub id: String,
    #[serde(default)]
    pub level_id: String,
    /// Structural system: `"foundation"`, `"floor"`, `"wall"`, or `"roof"`.
    #[serde(default)]
    pub system: String,
    /// Structural role identifier (e.g. `"stud"`, `"top_plate"`, `"post"`, `"purlin"`).
    #[serde(default)]
    pub role: String,
    /// Human-readable inspection readout shown when selected in 3D.
    #[serde(default)]
    pub label: String,
    pub start_m: Point3D,
    pub end_m: Point3D,
    /// Cross-section width in **meters** (or diameter when `shape == "cylinder"`).
    pub width_m: f64,
    /// Cross-section depth in **meters** (unused when `shape == "cylinder"`).
    pub depth_m: f64,
    /// Roll rotation around member axis in **radians**.
    #[serde(default)]
    pub roll_rad: f64,
    /// Primitive shape: `"box"` (default) or `"cylinder"`.
    #[serde(default = "default_box_shape")]
    pub shape: String,
    /// Material key: `"spf"`, `"pt_wood"`, `"lvl"`, `"concrete"`, or `"steel"`.
    #[serde(default = "default_spf_material")]
    pub material: String,
    /// Optional sRGB `[r, g, b]` color override in `0.0..=1.0`.
    #[serde(default)]
    pub color: Option<RgbColor>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SceneIR {
    pub schema_version: u32,
    #[serde(default)]
    pub plan_center_in: Point2D,
    #[serde(default)]
    pub sun: SunIR,
    #[serde(default)]
    pub levels: Vec<LevelIR>,
    #[serde(default)]
    pub walls: Vec<WallIR>,
    #[serde(default)]
    pub openings: Vec<OpeningIR>,
    #[serde(default)]
    pub rooms: Vec<RoomIR>,
    #[serde(default)]
    pub roofs: Vec<RoofIR>,
    #[serde(default)]
    pub footers: Vec<FooterIR>,
    #[serde(default)]
    pub rim_bands: Vec<RimBandIR>,
    #[serde(default)]
    pub stairs: Vec<StairIR>,
    #[serde(default)]
    pub fixtures: Vec<FixtureIR>,
    #[serde(default)]
    pub columns: Vec<ColumnIR>,
    #[serde(default)]
    pub beams: Vec<BeamIR>,
    #[serde(default)]
    pub railings: Vec<RailingIR>,
    #[serde(default)]
    pub custom_assets: Vec<CustomAssetIR>,
    #[serde(default)]
    pub framing_members: Vec<FramingMemberIR>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SceneDeltaIR {
    pub schema_version: u32,
    #[serde(default)]
    pub plan_center_in: Point2D,
    #[serde(default)]
    pub sun: SunIR,
    #[serde(default)]
    pub levels: Vec<LevelIR>,
    #[serde(default)]
    pub walls: Vec<WallIR>,
    #[serde(default)]
    pub openings: Vec<OpeningIR>,
    #[serde(default)]
    pub rooms: Vec<RoomIR>,
    #[serde(default)]
    pub roofs: Vec<RoofIR>,
    #[serde(default)]
    pub footers: Vec<FooterIR>,
    #[serde(default)]
    pub rim_bands: Vec<RimBandIR>,
    #[serde(default)]
    pub stairs: Vec<StairIR>,
    #[serde(default)]
    pub fixtures: Vec<FixtureIR>,
    #[serde(default)]
    pub columns: Vec<ColumnIR>,
    #[serde(default)]
    pub beams: Vec<BeamIR>,
    #[serde(default)]
    pub railings: Vec<RailingIR>,
    #[serde(default)]
    pub custom_assets: Vec<CustomAssetIR>,
    #[serde(default)]
    pub framing_members: Vec<FramingMemberIR>,
    #[serde(default)]
    pub removed_ids: Vec<String>,
}
