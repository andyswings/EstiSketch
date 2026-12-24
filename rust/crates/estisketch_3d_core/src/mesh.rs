//! GPU-agnostic mesh containers and procedural polygon extrusion builders.
//!
//! Coordinates are in **meters** using Z-up right-handed space.

use std::collections::HashMap;

use bytemuck::{Pod, Zeroable};
use glam::{Vec2, Vec3};
use serde::{Deserialize, Serialize};

/// Interleaved mesh vertex in meters (Z-up world coordinates).
#[repr(C)]
#[derive(Copy, Clone, Debug, PartialEq, Pod, Zeroable)]
pub struct Vertex {
    /// 3D world position `[x, y, z]` in meters.
    pub pos: [f32; 3],
    /// Unit surface normal `[nx, ny, nz]`.
    pub normal: [f32; 3],
    /// Planar texture coordinates `[u, v]` in meters/pattern units.
    pub uv: [f32; 2],
}

/// Procedural surface pattern selector shared with GLSL fragment shaders.
#[repr(u32)]
#[derive(Copy, Clone, Debug, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum MaterialStyle {
    Solid = 0,
    Wood = 1,
    Tile = 2,
    Brick = 3,
    Siding = 4,
    Stone = 5,
    Shingle = 6,
    Glass = 7,
    Concrete = 8,
    Herringbone = 9,
    Chevron = 10,
    TileOffsetHalf = 11,
    TileOffsetThird = 12,
    TileHex = 13,
    TileBasketweave = 14,
    CarpetPlush = 15,
    CarpetWeave = 16,
    VinylPlank = 17,
    WoodFine = 18,
    FabricWoven = 19,
    Leather = 20,
    Marble = 21,
    Granite = 22,
    BrushedMetal = 23,
    Porcelain = 24,
    Foliage = 25,
    Grass = 26,
}

impl MaterialStyle {
    /// Stable snake_case identifier written to `.glb` material extras (`estisketch_style`).
    ///
    /// Consumers such as the Blender bridge rebuild procedural shader graphs from this name,
    /// so values must stay stable across releases.
    pub fn as_str(self) -> &'static str {
        match self {
            MaterialStyle::Solid => "solid",
            MaterialStyle::Wood => "wood",
            MaterialStyle::Tile => "tile",
            MaterialStyle::Brick => "brick",
            MaterialStyle::Siding => "siding",
            MaterialStyle::Stone => "stone",
            MaterialStyle::Shingle => "shingle",
            MaterialStyle::Glass => "glass",
            MaterialStyle::Concrete => "concrete",
            MaterialStyle::Herringbone => "herringbone",
            MaterialStyle::Chevron => "chevron",
            MaterialStyle::TileOffsetHalf => "tile_offset_half",
            MaterialStyle::TileOffsetThird => "tile_offset_third",
            MaterialStyle::TileHex => "tile_hex",
            MaterialStyle::TileBasketweave => "tile_basketweave",
            MaterialStyle::CarpetPlush => "carpet_plush",
            MaterialStyle::CarpetWeave => "carpet_weave",
            MaterialStyle::VinylPlank => "vinyl_plank",
            MaterialStyle::WoodFine => "wood_fine",
            MaterialStyle::FabricWoven => "fabric_woven",
            MaterialStyle::Leather => "leather",
            MaterialStyle::Marble => "marble",
            MaterialStyle::Granite => "granite",
            MaterialStyle::BrushedMetal => "brushed_metal",
            MaterialStyle::Porcelain => "porcelain",
            MaterialStyle::Foliage => "foliage",
            MaterialStyle::Grass => "grass",
        }
    }

    /// Parse a style string (e.g. from `SceneIR` overrides or glTF `extras`) case-insensitively.
    pub fn from_str_lossy(raw: &str) -> Option<Self> {
        match raw.trim().to_lowercase().replace('-', "_").as_str() {
            "solid" => Some(Self::Solid),
            "wood" | "wood_plank" => Some(Self::Wood),
            "tile" => Some(Self::Tile),
            "brick" => Some(Self::Brick),
            "siding" => Some(Self::Siding),
            "stone" => Some(Self::Stone),
            "shingle" => Some(Self::Shingle),
            "glass" => Some(Self::Glass),
            "concrete" => Some(Self::Concrete),
            "herringbone" => Some(Self::Herringbone),
            "chevron" => Some(Self::Chevron),
            "tile_offset_half" => Some(Self::TileOffsetHalf),
            "tile_offset_third" => Some(Self::TileOffsetThird),
            "tile_hex" => Some(Self::TileHex),
            "tile_basketweave" => Some(Self::TileBasketweave),
            "carpet_plush" | "carpet_stipple" => Some(Self::CarpetPlush),
            "carpet_weave" => Some(Self::CarpetWeave),
            "vinyl_plank" => Some(Self::VinylPlank),
            "wood_fine" | "wood_furniture" | "primarywood" | "accentwood" => Some(Self::WoodFine),
            "fabric_woven" | "fabric" | "upholstery" | "linen" => Some(Self::FabricWoven),
            "leather" => Some(Self::Leather),
            "marble" => Some(Self::Marble),
            "granite" | "quartz" | "terrazzo" => Some(Self::Granite),
            "brushed_metal" | "metal" | "stainless" | "chrome" => Some(Self::BrushedMetal),
            "porcelain" | "ceramic" => Some(Self::Porcelain),
            "foliage" | "leaf" | "plant" => Some(Self::Foliage),
            "grass" | "lawn" | "turf" => Some(Self::Grass),
            _ => None,
        }
    }
}

/// Convert one display-referred sRGB channel (`0.0..=1.0`) to linear light.
pub fn srgb_to_linear(c: f32) -> f32 {
    let c = c.clamp(0.0, 1.0);
    if c <= 0.040_45 {
        c / 12.92
    } else {
        ((c + 0.055) / 1.055).powf(2.4)
    }
}

/// Convert one linear-light channel (`0.0..=1.0`) to display-referred sRGB.
pub fn linear_to_srgb(c: f32) -> f32 {
    let c = c.clamp(0.0, 1.0);
    if c <= 0.003_130_8 {
        c * 12.92
    } else {
        1.055 * c.powf(1.0 / 2.4) - 0.055
    }
}

/// Architectural PBR surface definition.
#[derive(Clone, Debug, PartialEq)]
pub struct MaterialDef {
    /// Human-readable material identifier.
    pub name: String,
    /// Display-referred **sRGB** RGBA base color (`[r, g, b, a]` in `0.0..=1.0`).
    ///
    /// The GL viewport shades these values directly; the `.glb` exporter converts RGB to
    /// linear light for glTF `baseColorFactor`, and the asset loader converts imported glTF
    /// linear factors back to sRGB so both paths stay consistent.
    pub base_color: [f32; 4],
    /// PBR roughness in `0.0..=1.0`.
    pub roughness: f32,
    /// PBR metallic factor in `0.0..=1.0`.
    pub metallic: f32,
    /// Procedural fragment shader pattern family.
    pub style: MaterialStyle,
    /// Pattern scale multiplier (`1.0` default).
    pub pattern_scale: f32,
    /// Pattern rotation in **degrees**.
    pub pattern_rotation_deg: f32,
    /// True when rendered in the alpha-blended transparent pass.
    pub transparent: bool,
    /// Optional registered albedo texture key (`TEXTURE1`) for imported or built-in PBR materials.
    pub albedo_texture: Option<String>,
    /// Optional registered OpenGL (+Y) tangent-space normal map key (`TEXTURE2`).
    pub normal_texture: Option<String>,
    /// Optional registered linear roughness map key (`TEXTURE3`, sampled from `.r`).
    pub roughness_texture: Option<String>,
    /// When `true`, shaders multiply `albedo_texture * base_color`; when `false`, `albedo_texture`
    /// is used directly (with `base_color` preserved as the procedural fallback).
    pub albedo_texture_is_tinted: bool,
    /// Linear-light RGB emissive radiance (`[0.0, 0.0, 0.0]` for non-emissive surfaces).
    pub emission: [f32; 3],
    /// Optical transmission factor in `0.0..=1.0` (`0.0` opaque, `> 0.5` architectural glass).
    pub transmission: f32,
    /// Dielectric index of refraction (`1.5` default architectural glass).
    pub ior: f32,
}

impl Default for MaterialDef {
    fn default() -> Self {
        Self {
            name: "Default".to_string(),
            base_color: [0.85, 0.85, 0.85, 1.0],
            roughness: 0.7,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            normal_texture: None,
            roughness_texture: None,
            albedo_texture_is_tinted: true,
            emission: [0.0, 0.0, 0.0],
            transmission: 0.0,
            ior: 1.5,
        }
    }
}

/// Quantized key used when deduplicating materials for `.glb` export.
pub type MaterialKey = (
    String,
    [u16; 4],
    u16,
    u16,
    u32,
    [bool; 2],
    [i32; 2],
    [Option<String>; 3],
    [u32; 3],
    u16,
    u16,
);

/// Read-only linear-light PBR parameter view extracted from [`MaterialDef`] for ray tracing.
#[derive(Copy, Clone, Debug, PartialEq)]
pub struct PbrMaterialParams<'a> {
    /// Human-readable material identifier.
    pub name: &'a str,
    /// Linear-light RGB base albedo in `0.0..=1.0`.
    pub base_color_linear: [f32; 3],
    /// Opacity alpha in `0.0..=1.0`.
    pub alpha: f32,
    /// PBR roughness in `0.0..=1.0`.
    pub roughness: f32,
    /// PBR metallic factor in `0.0..=1.0`.
    pub metallic: f32,
    /// Linear-light RGB emissive radiance (`>= 0.0`).
    pub emission: [f32; 3],
    /// Optical transmission factor in `0.0..=1.0`.
    pub transmission: f32,
    /// Dielectric index of refraction (`1.0..=4.0`).
    pub ior: f32,
    /// True when rendered in the alpha-blended transparent pass.
    pub transparent: bool,
    /// True when treated as thin-walled architectural glass for shadow attenuation.
    pub is_glass: bool,
    /// True when any emission channel is strictly positive (`> 1e-6`).
    pub is_emissive: bool,
    /// Procedural surface pattern family.
    pub style: MaterialStyle,
    /// Pattern scale multiplier.
    pub pattern_scale: f32,
    /// Pattern rotation in **degrees**.
    pub pattern_rotation_deg: f32,
    /// Optional registered albedo texture key.
    pub albedo_texture: Option<&'a str>,
    /// Optional registered OpenGL (+Y) tangent-space normal map key.
    pub normal_texture: Option<&'a str>,
    /// Optional registered linear roughness map key.
    pub roughness_texture: Option<&'a str>,
    /// Whether `albedo_texture` is multiplied by `base_color_linear`.
    pub albedo_texture_is_tinted: bool,
}

/// Flags classifying mesh part visibility in Dollhouse and X-Ray modes.
#[derive(Copy, Clone, Debug, Default)]
pub struct PartFlags {
    /// True for roofs and ceiling plates hidden by Auto-Hide Roofs.
    pub is_roof_or_ceiling: bool,
    /// True for structural wall faces rendered translucent in X-Ray mode.
    pub is_wall: bool,
}

impl MaterialDef {
    /// Convert display-referred sRGB `base_color` RGB channels into linear-light RGB.
    pub fn base_color_linear(&self) -> [f32; 3] {
        [
            srgb_to_linear(self.base_color[0]),
            srgb_to_linear(self.base_color[1]),
            srgb_to_linear(self.base_color[2]),
        ]
    }

    /// Return true when any emissive channel exceeds `1e-6`.
    pub fn is_emissive(&self) -> bool {
        self.emission.iter().any(|&c| c > 1e-6)
    }

    /// Return true when the surface represents architectural glass (`Glass` style or `transmission > 0.5`).
    pub fn is_architectural_glass(&self) -> bool {
        self.style == MaterialStyle::Glass || self.transmission > 0.5
    }

    /// Return a clamped linear-space PBR parameter view for ray-tracing evaluators.
    pub fn pbr_params(&self) -> PbrMaterialParams<'_> {
        PbrMaterialParams {
            name: &self.name,
            base_color_linear: self.base_color_linear(),
            alpha: self.base_color[3].clamp(0.0, 1.0),
            roughness: self.roughness.clamp(0.0, 1.0),
            metallic: self.metallic.clamp(0.0, 1.0),
            emission: [
                self.emission[0].max(0.0),
                self.emission[1].max(0.0),
                self.emission[2].max(0.0),
            ],
            transmission: self.transmission.clamp(0.0, 1.0),
            ior: self.ior.clamp(1.0, 4.0),
            transparent: self.transparent,
            is_glass: self.is_architectural_glass(),
            is_emissive: self.is_emissive(),
            style: self.style,
            pattern_scale: self.pattern_scale,
            pattern_rotation_deg: self.pattern_rotation_deg,
            albedo_texture: self.albedo_texture.as_deref(),
            normal_texture: self.normal_texture.as_deref(),
            roughness_texture: self.roughness_texture.as_deref(),
            albedo_texture_is_tinted: self.albedo_texture_is_tinted,
        }
    }

    /// Quantized key used when deduplicating materials for `.glb` export.
    pub fn quant_key(&self) -> MaterialKey {
        let q = |v: f32| (v.clamp(0.0, 1.0) * 1000.0).round() as u16;
        let qe = |v: f32| (v.clamp(0.0, 1000.0) * 100.0).round() as u32;
        (
            self.name.clone(),
            [
                q(self.base_color[0]),
                q(self.base_color[1]),
                q(self.base_color[2]),
                q(self.base_color[3]),
            ],
            q(self.roughness),
            q(self.metallic),
            self.style as u32,
            [self.transparent, self.albedo_texture_is_tinted],
            [
                (self.pattern_scale * 1000.0).round() as i32,
                (self.pattern_rotation_deg * 10.0).round() as i32,
            ],
            [
                self.albedo_texture.clone(),
                self.normal_texture.clone(),
                self.roughness_texture.clone(),
            ],
            [
                qe(self.emission[0]),
                qe(self.emission[1]),
                qe(self.emission[2]),
            ],
            q(self.transmission),
            (self.ior.clamp(1.0, 4.0) * 1000.0).round() as u16,
        )
    }
}

/// Single renderable and pickable sub-mesh belonging to a `SceneIR` entity.
#[derive(Clone, Debug)]
pub struct MeshPart {
    /// Source `SceneIR` entity identifier.
    pub entity_id: String,
    /// Entity category (`"wall"`, `"opening"`, `"room"`, `"roof"`, etc.).
    pub entity_kind: String,
    /// Level identifier for Dollhouse level filtering.
    pub level_id: String,
    /// Sub-part label (`"LeftFace"`, `"RightFace"`, `"Reveal"`, `"Glass"`, etc.).
    pub sub_part: String,
    /// True for roofs and ceiling plates hidden by Auto-Hide Roofs.
    pub is_roof_or_ceiling: bool,
    /// True for structural wall faces rendered translucent in X-Ray mode.
    pub is_wall: bool,
    /// Minimum Z coordinate in meters.
    pub z_min_m: f32,
    /// Maximum Z coordinate in meters.
    pub z_max_m: f32,
    /// Assigned PBR/stylized material definition.
    pub material: MaterialDef,
    /// Vertex buffer in meters (Z-up).
    pub vertices: Vec<Vertex>,
    /// Triangle index buffer (`len % 3 == 0`).
    pub indices: Vec<u32>,
}

impl MeshPart {
    /// Read-only slice of interleaved mesh vertices in world **meters** (Z-up).
    pub fn vertices(&self) -> &[Vertex] {
        &self.vertices
    }

    /// Read-only slice of raw triangle vertex indices (`len % 3 == 0`).
    pub fn indices(&self) -> &[u32] {
        &self.indices
    }

    /// Read-only slice of triangle index triples `[i0, i1, i2]`.
    pub fn triangles(&self) -> &[[u32; 3]] {
        self.indices.as_chunks::<3>().0
    }

    /// Number of complete triangles in this part.
    pub fn triangle_count(&self) -> usize {
        self.indices.len() / 3
    }

    /// Read-only reference to this part's [`MaterialDef`].
    pub fn material(&self) -> &MaterialDef {
        &self.material
    }

    /// Zero-copy byte slice over [`Vertex`] elements for GPU upload or hashing.
    pub fn vertex_bytes(&self) -> &[u8] {
        bytemuck::cast_slice(&self.vertices)
    }

    /// Return the three [`Vertex`] corners for `tri_index`, or `None` if out of bounds.
    pub fn triangle_vertices(&self, tri_index: usize) -> Option<[Vertex; 3]> {
        let &[i0, i1, i2] = self.triangles().get(tri_index)?;
        let v0 = *self.vertices.get(i0 as usize)?;
        let v1 = *self.vertices.get(i1 as usize)?;
        let v2 = *self.vertices.get(i2 as usize)?;
        Some([v0, v1, v2])
    }
}

/// Vertical elevation bounds for a single floor level in meters.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct LevelBounds {
    /// Level identifier.
    pub id: String,
    /// Display name.
    pub name: String,
    /// Floor top elevation in meters.
    pub elevation_m: f32,
    /// Ceiling/plate elevation (`elevation_m + height_m`) in meters.
    pub top_z_m: f32,
}

/// Serializable statistics for a compiled 3D scene mesh.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct MeshStats {
    /// Total generated mesh parts.
    pub part_count: usize,
    /// Total vertices across all parts.
    pub vertex_count: usize,
    /// Total triangles across all parts.
    pub triangle_count: usize,
    /// World axis-aligned bounding box minimum `[x, y, z]` in meters.
    pub bounds_min: [f32; 3],
    /// World axis-aligned bounding box maximum `[x, y, z]` in meters.
    pub bounds_max: [f32; 3],
}

/// Oriented exterior opening quad used as a light portal for interior GI importance sampling.
///
/// All coordinates and dimensions are in centered **meters** (right-handed **Z-up**).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct LightPortal {
    /// Source `OpeningIR` identifier.
    pub opening_id: String,
    /// Owning floor level identifier.
    pub level_id: String,
    /// Portal center `[x, y, z]` in world **meters**.
    pub center_m: [f32; 3],
    /// Unit tangent vector along the portal's horizontal width axis.
    pub tangent_u: [f32; 3],
    /// Unit tangent vector along the portal's vertical height axis.
    pub tangent_v: [f32; 3],
    /// Unit portal plane normal `[nx, ny, nz]`.
    pub normal: [f32; 3],
    /// Clear portal aperture width in **meters**.
    pub width_m: f32,
    /// Clear portal aperture height in **meters**.
    pub height_m: f32,
    /// Portal surface area (`width_m * height_m`) in **square meters**.
    pub area_m2: f32,
}

/// Complete triangulated scene output from [`crate::build_scene_mesh`].
#[derive(Clone, Debug, Default)]
pub struct BuiltSceneMesh {
    /// All generated mesh parts.
    pub parts: Vec<MeshPart>,
    /// World bounding box minimum `[x, y, z]` in meters.
    pub bounds_min: [f32; 3],
    /// World bounding box maximum `[x, y, z]` in meters.
    pub bounds_max: [f32; 3],
    /// Level elevation spans sorted by ascending `elevation_m`.
    pub levels: Vec<LevelBounds>,
    /// Exterior window and glazed door light portals extracted for CPU path tracing.
    pub portals: Vec<LightPortal>,
}

impl BuiltSceneMesh {
    /// Read-only slice of all compiled [`MeshPart`] entries.
    pub fn parts(&self) -> &[MeshPart] {
        &self.parts
    }

    /// Read-only slice of vertical [`LevelBounds`] sorted by ascending `elevation_m`.
    pub fn levels(&self) -> &[LevelBounds] {
        &self.levels
    }

    /// Read-only slice of extracted exterior [`LightPortal`] quads.
    pub fn portals(&self) -> &[LightPortal] {
        &self.portals
    }

    /// Compute aggregate vertex, triangle, and bounding-box statistics.
    pub fn stats(&self) -> MeshStats {
        let vertex_count: usize = self.parts.iter().map(|p| p.vertices.len()).sum();
        let triangle_count: usize = self.parts.iter().map(|p| p.indices.len() / 3).sum();
        MeshStats {
            part_count: self.parts.len(),
            vertex_count,
            triangle_count,
            bounds_min: self.bounds_min,
            bounds_max: self.bounds_max,
        }
    }

    /// Recompute `bounds_min` and `bounds_max` in meters from current parts.
    pub fn recompute_bounds(&mut self) {
        let mut min_v = Vec3::splat(f32::INFINITY);
        let mut max_v = Vec3::splat(f32::NEG_INFINITY);
        let mut any = false;
        for part in &self.parts {
            for v in &part.vertices {
                let p = Vec3::from_array(v.pos);
                min_v = min_v.min(p);
                max_v = max_v.max(p);
                any = true;
            }
        }
        if any {
            self.bounds_min = min_v.to_array();
            self.bounds_max = max_v.to_array();
        } else {
            self.bounds_min = [-2.0, -2.0, 0.0];
            self.bounds_max = [2.0, 2.0, 3.0];
        }
    }
}

/// Stateful triangle mesh accumulator producing [`MeshPart`] instances.
#[derive(Default)]
pub struct MeshBuilder {
    vertices: Vec<Vertex>,
    indices: Vec<u32>,
    z_min: f32,
    z_max: f32,
    has_verts: bool,
}

impl MeshBuilder {
    /// Create an empty mesh builder.
    pub fn new() -> Self {
        Self {
            vertices: Vec::new(),
            indices: Vec::new(),
            z_min: f32::INFINITY,
            z_max: f32::NEG_INFINITY,
            has_verts: false,
        }
    }

    /// Return true when no triangles have been emitted yet.
    pub fn is_empty(&self) -> bool {
        self.indices.is_empty()
    }

    fn record_z(&mut self, z: f32) {
        if !self.has_verts {
            self.z_min = z;
            self.z_max = z;
            self.has_verts = true;
        } else {
            self.z_min = self.z_min.min(z);
            self.z_max = self.z_max.max(z);
        }
    }

    fn push_vertex(&mut self, pos: Vec3, normal: Vec3, uv: [f32; 2]) -> u32 {
        self.record_z(pos.z);
        let idx = self.vertices.len() as u32;
        self.vertices.push(Vertex {
            pos: pos.to_array(),
            normal: normal.normalize_or_zero().to_array(),
            uv,
        });
        idx
    }

    /// Emit one CCW triangle `(a, b, c)` with auto-computed outward face normal.
    pub fn push_tri(&mut self, a: Vec3, b: Vec3, c: Vec3, uvs: [[f32; 2]; 3]) {
        let normal = (b - a).cross(c - a);
        if normal.length_squared() <= 1e-12 {
            return;
        }
        let n = normal.normalize();
        let ia = self.push_vertex(a, n, uvs[0]);
        let ib = self.push_vertex(b, n, uvs[1]);
        let ic = self.push_vertex(c, n, uvs[2]);
        self.indices.extend_from_slice(&[ia, ib, ic]);
    }

    /// Emit a planar CCW quad `(a, b, c, d)` with automatic outward normal & box UVs.
    pub fn push_quad(&mut self, a: Vec3, b: Vec3, c: Vec3, d: Vec3) {
        let e1 = b - a;
        let e2 = d - a;
        let normal = e1.cross(c - a);
        if normal.length_squared() <= 1e-12 {
            return;
        }
        let n = normal.normalize();
        let u_len = e1.length();
        let v_len = e2.length();
        let ia = self.push_vertex(a, n, [0.0, 0.0]);
        let ib = self.push_vertex(b, n, [u_len, 0.0]);
        let ic = self.push_vertex(c, n, [u_len, v_len]);
        let id = self.push_vertex(d, n, [0.0, v_len]);
        self.indices.extend_from_slice(&[ia, ib, ic, ia, ic, id]);
    }

    /// Emit a quad with explicit per-corner texture coordinates `(u, v)`.
    pub fn push_quad_uv(&mut self, pts: [Vec3; 4], uvs: [[f32; 2]; 4]) {
        let normal = (pts[1] - pts[0]).cross(pts[2] - pts[0]);
        if normal.length_squared() <= 1e-12 {
            return;
        }
        let n = normal.normalize();
        let ia = self.push_vertex(pts[0], n, uvs[0]);
        let ib = self.push_vertex(pts[1], n, uvs[1]);
        let ic = self.push_vertex(pts[2], n, uvs[2]);
        let id = self.push_vertex(pts[3], n, uvs[3]);
        self.indices.extend_from_slice(&[ia, ib, ic, ia, ic, id]);
    }

    /// Emit a solid axis-aligned box rotated around Z at `origin` (`size = [w, d, h]` in meters).
    ///
    /// Local extents cover `[-w/2..w/2] x [-d/2..d/2] x [z_off..z_off+h]`.
    pub fn push_oriented_box(
        &mut self,
        origin: Vec3,
        rot_z_rad: f32,
        center_offset: Vec3,
        size: Vec3,
    ) {
        let hw = size.x * 0.5;
        let hd = size.y * 0.5;
        let hz = size.z * 0.5;
        if hw <= 1e-5 || hd <= 1e-5 || hz <= 1e-5 {
            return;
        }
        let (sr, cr) = rot_z_rad.sin_cos();
        let xf = |lx: f32, ly: f32, lz: f32| -> Vec3 {
            let p = center_offset + Vec3::new(lx, ly, lz);
            origin + Vec3::new(p.x * cr - p.y * sr, p.x * sr + p.y * cr, p.z)
        };

        let c000 = xf(-hw, -hd, -hz);
        let c100 = xf(hw, -hd, -hz);
        let c110 = xf(hw, hd, -hz);
        let c010 = xf(-hw, hd, -hz);
        let c001 = xf(-hw, -hd, hz);
        let c101 = xf(hw, -hd, hz);
        let c111 = xf(hw, hd, hz);
        let c011 = xf(-hw, hd, hz);

        self.push_quad(c001, c101, c111, c011); // +Z top
        self.push_quad(c010, c110, c100, c000); // -Z bottom
        self.push_quad(c000, c100, c101, c001); // -Y front
        self.push_quad(c110, c010, c011, c111); // +Y back
        self.push_quad(c100, c110, c111, c101); // +X right
        self.push_quad(c010, c000, c001, c011); // -X left
    }

    /// Emit a chamfered box (`size = [w, d, h]` meters) with beveled top and vertical corners.
    pub fn push_beveled_box(
        &mut self,
        origin: Vec3,
        rot_z_rad: f32,
        center_offset: Vec3,
        size: Vec3,
        bevel: f32,
    ) {
        let b = bevel
            .max(0.0)
            .min(size.x * 0.2)
            .min(size.y * 0.2)
            .min(size.z * 0.25);
        if b <= 1e-4 {
            self.push_oriented_box(origin, rot_z_rad, center_offset, size);
            return;
        }
        // Main body + slightly inset chamfered top cap so silhouette reads softly without Z-fighting
        let body_h = (size.z - b).max(1e-4);
        self.push_oriented_box(
            origin,
            rot_z_rad,
            center_offset + Vec3::new(0.0, 0.0, -b * 0.5),
            Vec3::new(size.x, size.y, body_h),
        );
        self.push_oriented_box(
            origin,
            rot_z_rad,
            center_offset + Vec3::new(0.0, 0.0, size.z * 0.5 - b * 0.5),
            Vec3::new(
                (size.x - 2.0 * b).max(1e-4),
                (size.y - 2.0 * b).max(1e-4),
                b,
            ),
        );
    }

    /// Emit a closed vertical/tapered cylinder (`radii = [r_bot, r_top]`, `base_offset` bottom center).
    pub fn push_cylinder(
        &mut self,
        origin: Vec3,
        rot_z_rad: f32,
        base_offset: Vec3,
        radii: [f32; 2],
        height: f32,
        segments: usize,
    ) {
        let rb = radii[0].max(1e-4);
        let rt = radii[1].max(1e-4);
        let h = height.max(1e-4);
        let n = segments.clamp(6, 32);
        let (sr, cr) = rot_z_rad.sin_cos();
        let xf = |lx: f32, ly: f32, lz: f32| -> Vec3 {
            let p = base_offset + Vec3::new(lx, ly, lz);
            origin + Vec3::new(p.x * cr - p.y * sr, p.x * sr + p.y * cr, p.z)
        };

        let mut bot_pts: Vec<Vec3> = Vec::with_capacity(n);
        let mut top_pts: Vec<Vec3> = Vec::with_capacity(n);
        for i in 0..n {
            let ang = (i as f32) * std::f32::consts::TAU / (n as f32);
            let (sa, ca) = ang.sin_cos();
            bot_pts.push(xf(rb * ca, rb * sa, 0.0));
            top_pts.push(xf(rt * ca, rt * sa, h));
        }

        let c_bot = xf(0.0, 0.0, 0.0);
        let c_top = xf(0.0, 0.0, h);
        for i in 0..n {
            let j = (i + 1) % n;
            self.push_quad(bot_pts[i], bot_pts[j], top_pts[j], top_pts[i]);
            self.push_tri(
                c_top,
                top_pts[i],
                top_pts[j],
                [[0.5, 0.5], [1.0, 0.5], [0.8, 0.9]],
            );
            self.push_tri(
                c_bot,
                bot_pts[j],
                bot_pts[i],
                [[0.5, 0.5], [0.8, 0.9], [1.0, 0.5]],
            );
        }
    }

    /// Extrude a 2D polygon (`outer`) with optional interior holes from `z_bot` to `z_top` (meters).
    pub fn push_extruded_polygon(
        &mut self,
        outer_in: &[[f64; 2]],
        holes_in: &[Vec<[f64; 2]>],
        z_bot: f32,
        z_top: f32,
    ) {
        self.push_extruded_polygon_with_bottom(None, outer_in, holes_in, z_bot, z_top);
    }

    /// Extrude a 2D polygon (`outer`), optionally routing the `-Z` bottom cap into `bottom_mb`.
    pub fn push_extruded_polygon_with_bottom(
        &mut self,
        mut bottom_mb: Option<&mut MeshBuilder>,
        outer_in: &[[f64; 2]],
        holes_in: &[Vec<[f64; 2]>],
        z_bot: f32,
        z_top: f32,
    ) {
        if (z_top - z_bot).abs() <= 1e-5 {
            return;
        }
        let z0 = z_bot.min(z_top);
        let z1 = z_bot.max(z_top);

        let mut outer = clean_ring_2d(outer_in, 1e-4);
        if outer.len() < 3 {
            return;
        }
        if signed_area_2d(&outer) < 0.0 {
            outer.reverse();
        }

        // Clean, clip to supporting outer edges when flush/overhanging, and orient CW for earcutr.
        let mut valid_holes: Vec<Vec<Vec2>> = Vec::new();
        for raw_hole in holes_in {
            let mut hole = clean_ring_2d(raw_hole, 1e-4);
            if hole.len() < 3 {
                continue;
            }
            if !hole.iter().all(|&p| pt_in_ring_2d(p, &outer)) {
                hole = dedup_ring_2d(clip_hole_to_supporting_edges(&hole, &outer, 0.002), 1e-4);
            }
            if hole.len() < 3 || signed_area_2d(&hole).abs() <= 1e-4 {
                continue;
            }
            if signed_area_2d(&hole) > 0.0 {
                hole.reverse();
            }
            if hole.iter().all(|&p| pt_in_ring_2d(p, &outer))
                && !rings_edges_cross(&hole, &outer)
                && valid_holes
                    .iter()
                    .all(|prev| !rings_edges_cross(&hole, prev))
            {
                valid_holes.push(hole);
            }
        }

        // Try triangulating with holes first; if invalid overlap causes empty earcut, retry outer only.
        let mut used_holes = !valid_holes.is_empty();
        let mut tri_data = flatten_for_earcut(&outer, &valid_holes);
        let mut tris =
            earcutr::earcut(&tri_data.coords, &tri_data.hole_indices, 2).unwrap_or_default();
        if tris.is_empty() && used_holes {
            used_holes = false;
            tri_data = flatten_for_earcut(&outer, &[]);
            tris = earcutr::earcut(&tri_data.coords, &[], 2).unwrap_or_default();
        }
        if tris.is_empty() {
            return;
        }

        // Top cap (+Z normal) and bottom cap (-Z normal)
        for &[i0, i1, i2] in tris.as_chunks::<3>().0 {
            let p0 = tri_data.points[i0];
            let p1 = tri_data.points[i1];
            let p2 = tri_data.points[i2];

            self.push_tri(
                Vec3::new(p0.x, p0.y, z1),
                Vec3::new(p1.x, p1.y, z1),
                Vec3::new(p2.x, p2.y, z1),
                [[p0.x, p0.y], [p1.x, p1.y], [p2.x, p2.y]],
            );
            let target_bot = match bottom_mb.as_deref_mut() {
                Some(bm) => bm,
                None => self,
            };
            target_bot.push_tri(
                Vec3::new(p0.x, p0.y, z0),
                Vec3::new(p2.x, p2.y, z0),
                Vec3::new(p1.x, p1.y, z0),
                [[p0.x, p0.y], [p2.x, p2.y], [p1.x, p1.y]],
            );
        }

        // Outer perimeter walls (CCW loop -> outward normals)
        emit_ring_walls(self, &outer, z0, z1);

        // Hole walls (CW loop -> normals pointing into the hole cavity)
        if used_holes {
            for hole in &valid_holes {
                emit_ring_walls(self, hole, z0, z1);
            }
        }
    }

    /// Finalize into a [`MeshPart`] if non-empty.
    pub fn into_part(
        self,
        entity_id: impl Into<String>,
        entity_kind: impl Into<String>,
        level_id: impl Into<String>,
        sub_part: impl Into<String>,
        flags: PartFlags,
        material: MaterialDef,
    ) -> Option<MeshPart> {
        if self.indices.is_empty() {
            return None;
        }
        Some(MeshPart {
            entity_id: entity_id.into(),
            entity_kind: entity_kind.into(),
            level_id: level_id.into(),
            sub_part: sub_part.into(),
            is_roof_or_ceiling: flags.is_roof_or_ceiling,
            is_wall: flags.is_wall,
            z_min_m: self.z_min,
            z_max_m: self.z_max,
            material,
            vertices: self.vertices,
            indices: self.indices,
        })
    }
}

struct EarcutInput {
    coords: Vec<f64>,
    hole_indices: Vec<usize>,
    points: Vec<Vec2>,
}

fn flatten_for_earcut(outer: &[Vec2], holes: &[Vec<Vec2>]) -> EarcutInput {
    let mut coords =
        Vec::with_capacity((outer.len() + holes.iter().map(|h| h.len()).sum::<usize>()) * 2);
    let mut points = Vec::new();
    let mut hole_indices = Vec::with_capacity(holes.len());

    for &p in outer {
        coords.push(p.x as f64);
        coords.push(p.y as f64);
        points.push(p);
    }
    for hole in holes {
        if hole.len() < 3 {
            continue;
        }
        hole_indices.push(points.len());
        for &p in hole {
            coords.push(p.x as f64);
            coords.push(p.y as f64);
            points.push(p);
        }
    }
    EarcutInput {
        coords,
        hole_indices,
        points,
    }
}

fn emit_ring_walls(builder: &mut MeshBuilder, ring: &[Vec2], z0: f32, z1: f32) {
    let n = ring.len();
    for i in 0..n {
        let a = ring[i];
        let b = ring[(i + 1) % n];
        if a.distance(b) <= 1e-5 {
            continue;
        }
        builder.push_quad(
            Vec3::new(a.x, a.y, z0),
            Vec3::new(b.x, b.y, z0),
            Vec3::new(b.x, b.y, z1),
            Vec3::new(a.x, a.y, z1),
        );
    }
}

pub(crate) fn dedup_ring_2d(pts: Vec<Vec2>, tol: f32) -> Vec<Vec2> {
    let mut out: Vec<Vec2> = Vec::with_capacity(pts.len());
    for v in pts {
        if out.last().is_none_or(|prev| prev.distance(v) > tol) {
            out.push(v);
        }
    }
    if out.len() >= 2 && out[0].distance(*out.last().unwrap_or(&out[0])) <= tol {
        out.pop();
    }
    out
}

pub(crate) fn clean_ring_2d(pts: &[[f64; 2]], tol: f32) -> Vec<Vec2> {
    let raw: Vec<Vec2> = pts
        .iter()
        .map(|pt| Vec2::new(pt[0] as f32, pt[1] as f32))
        .collect();
    dedup_ring_2d(raw, tol)
}

fn clip_hole_to_supporting_edges(hole: &[Vec2], outer: &[Vec2], inset: f32) -> Vec<Vec2> {
    let mut poly = hole.to_vec();
    let n = outer.len();
    for i in 0..n {
        if poly.len() < 3 {
            break;
        }
        let a = outer[i];
        let b = outer[(i + 1) % n];
        let edge = b - a;
        if edge.length_squared() <= 1e-10 {
            continue;
        }
        // Only clip against supporting half-planes of CCW outer boundary (safe for concave rooms).
        let is_supporting = outer.iter().all(|&v| edge.perp_dot(v - a) >= -1e-4);
        if !is_supporting {
            continue;
        }
        let n_in = Vec2::new(-edge.y, edge.x).normalize_or_zero();
        let origin = a + n_in * inset;
        let mut next: Vec<Vec2> = Vec::with_capacity(poly.len() + 1);
        let mut prev = poly[poly.len() - 1];
        let mut prev_d = (prev - origin).dot(n_in);
        for &cur in &poly {
            let cur_d = (cur - origin).dot(n_in);
            if cur_d >= 0.0 {
                if prev_d < 0.0 {
                    let t = prev_d / (prev_d - cur_d);
                    next.push(prev.lerp(cur, t));
                }
                next.push(cur);
            } else if prev_d >= 0.0 {
                let t = prev_d / (prev_d - cur_d);
                next.push(prev.lerp(cur, t));
            }
            prev = cur;
            prev_d = cur_d;
        }
        poly = next;
    }
    poly
}

fn segments_properly_intersect(a0: Vec2, a1: Vec2, b0: Vec2, b1: Vec2) -> bool {
    let da = a1 - a0;
    let db = b1 - b0;
    let den = da.perp_dot(db);
    if den.abs() <= 1e-8 {
        return false;
    }
    let rel = b0 - a0;
    let t = rel.perp_dot(db) / den;
    let u = rel.perp_dot(da) / den;
    t > 1e-5 && t < 1.0 - 1e-5 && u > 1e-5 && u < 1.0 - 1e-5
}

fn rings_edges_cross(ring_a: &[Vec2], ring_b: &[Vec2]) -> bool {
    for i in 0..ring_a.len() {
        let a0 = ring_a[i];
        let a1 = ring_a[(i + 1) % ring_a.len()];
        for j in 0..ring_b.len() {
            let b0 = ring_b[j];
            let b1 = ring_b[(j + 1) % ring_b.len()];
            if segments_properly_intersect(a0, a1, b0, b1) {
                return true;
            }
        }
    }
    false
}

pub(crate) fn signed_area_2d(pts: &[Vec2]) -> f32 {
    let n = pts.len();
    if n < 3 {
        return 0.0;
    }
    let mut s = 0.0f32;
    for i in 0..n {
        let p0 = pts[i];
        let p1 = pts[(i + 1) % n];
        s += p0.x * p1.y - p1.x * p0.y;
    }
    0.5 * s
}

pub(crate) fn pt_in_ring_2d(p: Vec2, ring: &[Vec2]) -> bool {
    let n = ring.len();
    if n < 3 {
        return false;
    }
    let mut inside = false;
    for i in 0..n {
        let a = ring[i];
        let b = ring[(i + 1) % n];
        if ((a.y > p.y) != (b.y > p.y))
            && (p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y + 1e-12) + a.x)
        {
            inside = !inside;
        }
    }
    inside
}

/// Aggregated point-light descriptor derived from emissive fixture geometry.
#[derive(Clone, Debug, PartialEq)]
pub struct ExtractedPointLight {
    /// Source entity identifier owning the emissive parts.
    pub entity_id: String,
    /// Floor level identifier containing the fixture.
    pub level_id: String,
    /// True when any contributing part belongs to roof/ceiling geometry.
    pub is_roof_or_ceiling: bool,
    /// Minimum Z coordinate across contributing parts in **meters**.
    pub z_min_m: f32,
    /// Maximum Z coordinate across contributing parts in **meters**.
    pub z_max_m: f32,
    /// Area-weighted centroid in **meters** (Z-up world coordinates).
    pub pos: [f32; 3],
    /// Normalized linear-light RGB color tint (peak channel `<= 1.0`).
    pub tint: [f32; 3],
    /// Dimensionless OpenGL point-light intensity scalar in `1.1..=3.4`.
    pub gl_intensity: f32,
    /// Effective attenuation radius in **meters** in `4.5..=8.5`.
    pub range_m: f32,
}

/// Group emissive [`MeshPart`] triangles by `entity_id` into scene point lights.
pub fn extract_point_lights(mesh: &BuiltSceneMesh) -> Vec<ExtractedPointLight> {
    struct Accum {
        entity_id: String,
        level_id: String,
        is_roof_or_ceiling: bool,
        z_min_m: f32,
        z_max_m: f32,
        pos_sum: Vec3,
        area_sum: f32,
        emission_power_sum: Vec3,
    }

    let mut groups: HashMap<String, Accum> = HashMap::new();
    for part in &mesh.parts {
        if !part.material.is_emissive() {
            continue;
        }
        let em = Vec3::from_array(part.material.emission);
        if em.max_element() <= 1e-6 {
            continue;
        }
        let mut part_area = 0.0f32;
        let mut part_centroid_sum = Vec3::ZERO;
        for &[i0, i1, i2] in part.triangles() {
            let (Some(v0), Some(v1), Some(v2)) = (
                part.vertices.get(i0 as usize),
                part.vertices.get(i1 as usize),
                part.vertices.get(i2 as usize),
            ) else {
                continue;
            };
            let p0 = Vec3::from_array(v0.pos);
            let p1 = Vec3::from_array(v1.pos);
            let p2 = Vec3::from_array(v2.pos);
            let area = 0.5 * (p1 - p0).cross(p2 - p0).length();
            if area <= 1e-8 || !area.is_finite() {
                continue;
            }
            part_area += area;
            part_centroid_sum += ((p0 + p1 + p2) / 3.0) * area;
        }
        if part_area <= 1e-8 {
            continue;
        }
        let entry = groups
            .entry(part.entity_id.clone())
            .or_insert_with(|| Accum {
                entity_id: part.entity_id.clone(),
                level_id: part.level_id.clone(),
                is_roof_or_ceiling: part.is_roof_or_ceiling,
                z_min_m: part.z_min_m,
                z_max_m: part.z_max_m,
                pos_sum: Vec3::ZERO,
                area_sum: 0.0,
                emission_power_sum: Vec3::ZERO,
            });
        entry.is_roof_or_ceiling |= part.is_roof_or_ceiling;
        entry.z_min_m = entry.z_min_m.min(part.z_min_m);
        entry.z_max_m = entry.z_max_m.max(part.z_max_m);
        entry.pos_sum += part_centroid_sum;
        entry.area_sum += part_area;
        entry.emission_power_sum += em * part_area;
    }

    let mut lights: Vec<ExtractedPointLight> = Vec::with_capacity(groups.len());
    for acc in groups.into_values() {
        if acc.area_sum <= 1e-8 {
            continue;
        }
        let mut pos = acc.pos_sum / acc.area_sum;
        if acc.is_roof_or_ceiling {
            // Drop ceiling-flush diffusers slightly below ceiling plane to avoid self-occlusion.
            pos.z -= 0.06;
        }
        let mean_rgb = acc.emission_power_sum / acc.area_sum;
        let mean_emit = (mean_rgb.x + mean_rgb.y + mean_rgb.z) / 3.0;
        let tint = mean_rgb / mean_rgb.max_element().max(1e-4);
        let power = (acc.area_sum * mean_emit * std::f32::consts::PI).sqrt();
        let gl_intensity = (power * 1.25).clamp(1.1, 3.4);
        let range_m = (4.5 + power * 1.4).clamp(4.5, 8.5);
        lights.push(ExtractedPointLight {
            entity_id: acc.entity_id,
            level_id: acc.level_id,
            is_roof_or_ceiling: acc.is_roof_or_ceiling,
            z_min_m: acc.z_min_m,
            z_max_m: acc.z_max_m,
            pos: pos.to_array(),
            tint: tint.to_array(),
            gl_intensity,
            range_m,
        });
    }
    lights.sort_by(|a, b| {
        a.level_id
            .cmp(&b.level_id)
            .then_with(|| a.entity_id.cmp(&b.entity_id))
    });
    lights
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mesh_part_accessors_and_pbr_params_work() {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 0.5),
            0.0,
            Vec3::ZERO,
            Vec3::new(2.0, 1.0, 1.0),
        );
        let mat = MaterialDef {
            name: "WarmLamp".to_string(),
            base_color: [0.5, 0.5, 0.5, 0.8],
            roughness: 0.3,
            metallic: 0.1,
            emission: [2.0, 1.5, 1.0],
            transmission: 0.75,
            ior: 1.52,
            ..MaterialDef::default()
        };
        let part = mb
            .into_part("e1", "fixture", "lvl_0", "Shade", PartFlags::default(), mat)
            .expect("part");
        assert_eq!(part.triangle_count(), 12);
        assert_eq!(part.triangles().len(), 12);
        assert_eq!(part.indices().len(), 36);
        assert_eq!(
            part.vertex_bytes().len(),
            std::mem::size_of_val(part.vertices())
        );
        assert!(part.triangle_vertices(0).is_some());
        assert!(part.triangle_vertices(12).is_none());

        let pbr = part.material().pbr_params();
        assert_eq!(pbr.name, "WarmLamp");
        assert!(pbr.is_emissive);
        assert!(pbr.is_glass);
        assert!((pbr.base_color_linear[0] - srgb_to_linear(0.5)).abs() < 1e-6);
        assert!((pbr.alpha - 0.8).abs() < 1e-6);
        assert!((pbr.ior - 1.52).abs() < 1e-6);

        let mut other = part.material().clone();
        other.emission = [0.0, 0.0, 0.0];
        assert_ne!(part.material().quant_key(), other.quant_key());
        other = part.material().clone();
        other.transmission = 0.0;
        assert_ne!(part.material().quant_key(), other.quant_key());
        other = part.material().clone();
        other.ior = 1.33;
        assert_ne!(part.material().quant_key(), other.quant_key());
    }
}
