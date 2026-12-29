//! Pure-Rust binary glTF 2.0 (`.glb`) asset loader and cached [`AssetLibrary`].
//!
//! Parses bundled `CC0-1.0` architectural asset packs defined in `manifest.json`
//! and converts glTF Y-up meters `(x, y, z)` back to EstiSketch Z-up meters
//! `(x, -z, y)`, scaling cleanly to the placed fixture's `(width, depth, height)`.

use std::collections::{HashMap, HashSet};
use std::path::{Path, PathBuf};

use glam::{Mat3, Vec2, Vec3};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::glb_export::export_loaded_asset_to_glb;
use crate::materials::infer_style_from_slot_name;
use crate::mesh::{linear_to_srgb, MaterialDef, MaterialStyle, MeshPart, Vertex};
use crate::scene_ir::{apply_fixture_material_overrides, CustomAssetIR, FixtureIR};

const GLB_MAGIC: u32 = 0x4654_6C67;
const CHUNK_JSON: u32 = 0x4E4F_534A;
const CHUNK_BIN: u32 = 0x004E_4942;

/// Entry in `src/EstiSketch/assets_3d/manifest.json` (v1 or v2).
#[derive(Clone, Debug, PartialEq, Deserialize)]
pub struct AssetManifestEntry {
    /// Optional generator type (`"glb"` or `"parametric_rust"`).
    #[serde(default)]
    pub generator: Option<String>,
    /// Relative path to `.glb` file under asset root (None for parametric Rust entries).
    #[serde(default)]
    pub glb: Option<String>,
    /// SPDX license identifier (e.g. `"CC0-1.0"`).
    #[serde(default)]
    pub license: String,
    /// Attribution/origin note.
    #[serde(default)]
    pub source: String,
    /// Native model bounding box `[w, d, h]` in meters.
    #[serde(default)]
    pub native_size_m: [f32; 3],
    /// Origin convention (`"bottom_center"`).
    #[serde(default)]
    pub anchor: String,
    /// Material names allowed to receive user `fill_color` tint.
    #[serde(default)]
    pub recolor_slots: Vec<String>,
}

#[derive(Clone, Debug, PartialEq)]
struct ManifestRecord {
    entry: AssetManifestEntry,
    root_dir: PathBuf,
}

#[derive(Clone, Debug, Deserialize)]
struct ManifestV2Envelope {
    #[serde(default)]
    #[allow(dead_code)]
    schema_version: u32,
    assets: HashMap<String, AssetManifestEntry>,
}

/// Decoded mesh primitive stored in normalized local Z-up meters (centered around origin XY, z>=0).
#[derive(Clone, Debug)]
pub struct LoadedGlbPrimitive {
    pub material: MaterialDef,
    pub vertices: Vec<Vertex>,
    pub indices: Vec<u32>,
}

impl LoadedGlbPrimitive {
    /// Read-only slice of local-space vertices in **meters** (Z-up).
    pub fn vertices(&self) -> &[Vertex] {
        &self.vertices
    }

    /// Read-only slice of triangle vertex indices (`len % 3 == 0`).
    pub fn indices(&self) -> &[u32] {
        &self.indices
    }

    /// Read-only slice of triangle index triples `[i0, i1, i2]`.
    pub fn triangles(&self) -> &[[u32; 3]] {
        self.indices.as_chunks::<3>().0
    }

    /// Number of complete triangles in this primitive.
    pub fn triangle_count(&self) -> usize {
        self.indices.len() / 3
    }

    /// Read-only reference to this primitive's [`MaterialDef`].
    pub fn material(&self) -> &MaterialDef {
        &self.material
    }
}

/// Decoded `.glb` template with native bounding box in Z-up meters.
#[derive(Clone, Debug)]
pub struct LoadedGlbAsset {
    pub primitives: Vec<LoadedGlbPrimitive>,
    pub size_m: [f32; 3],
}

/// Cached `manifest.json` and parsed `.glb` asset registry supporting multiple root directories.
#[derive(Clone, Debug, Default)]
pub struct AssetLibrary {
    root_dir: Option<PathBuf>,
    manifest: HashMap<String, ManifestRecord>,
    cache: HashMap<String, Option<LoadedGlbAsset>>,
}

fn parse_manifest_entries(raw: &str) -> Result<HashMap<String, AssetManifestEntry>, String> {
    if let Ok(v2) = serde_json::from_str::<ManifestV2Envelope>(raw) {
        return Ok(v2.assets);
    }
    serde_json::from_str::<HashMap<String, AssetManifestEntry>>(raw)
        .map_err(|e| format!("Invalid manifest JSON: {e}"))
}

/// Maximum allowed on-disk 3D asset, manifest, or MTL file size before reading into memory.
const MAX_ASSET_FILE_BYTES: u64 = 100 * 1024 * 1024;

fn read_bounded_bytes(path: &Path, max_bytes: u64) -> Result<Vec<u8>, String> {
    let meta = std::fs::metadata(path).map_err(|e| format!("Stat {}: {e}", path.display()))?;
    if meta.len() > max_bytes {
        return Err(format!(
            "Asset file '{}' exceeds safety limit ({max_bytes} bytes)",
            path.display()
        ));
    }
    std::fs::read(path).map_err(|e| format!("Read {}: {e}", path.display()))
}

fn read_bounded_string(path: &Path, max_bytes: u64) -> Result<String, String> {
    let raw = read_bounded_bytes(path, max_bytes)?;
    String::from_utf8(raw).map_err(|e| format!("UTF-8 {}: {e}", path.display()))
}

/// Resolve a relative asset path inside `root`, rejecting absolute paths, `..`, and escapes.
fn resolve_safe_relative_path(root: &Path, rel: &str) -> Result<PathBuf, String> {
    let normalized = rel.trim().replace('\\', "/");
    if normalized.is_empty() {
        return Err("Empty asset path".to_string());
    }
    let rel_path = Path::new(&normalized);
    if rel_path.is_absolute()
        || rel_path
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(format!("Unsafe relative asset path '{rel}'"));
    }
    let joined = root.join(rel_path);
    if let (Ok(root_canon), Ok(joined_canon)) = (root.canonicalize(), joined.canonicalize()) {
        if !joined_canon.starts_with(&root_canon) {
            return Err(format!("Asset path escapes root directory: '{rel}'"));
        }
        return Ok(joined_canon);
    }
    Ok(joined)
}

fn has_parent_dir_component(path: &Path) -> bool {
    path.components()
        .any(|c| matches!(c, std::path::Component::ParentDir))
}

impl AssetLibrary {
    /// Load `manifest.json` from `root_dir` if present (non-fatal on missing directory).
    pub fn load_from_dir(root_dir: impl AsRef<Path>) -> Result<Self, String> {
        let root = root_dir.as_ref().to_path_buf();
        let mut lib = Self {
            root_dir: Some(root.clone()),
            manifest: HashMap::new(),
            cache: HashMap::new(),
        };
        let _ = lib.add_asset_root(root)?;
        Ok(lib)
    }

    fn insert_manifest_record(&mut self, key: String, record: ManifestRecord) -> bool {
        if self.manifest.get(&key) == Some(&record) {
            return false;
        }
        self.cache.remove(&key);
        self.manifest.insert(key, record);
        true
    }

    /// Merge another asset directory (containing `manifest.json` or `*/manifest.json`) into this
    /// registry, returning `(entries_seen, any_changed)`.
    ///
    /// Unchanged manifest records are left untouched so already-decoded `.glb` meshes stay cached.
    pub fn add_asset_root_with_change_flag(
        &mut self,
        root_dir: impl AsRef<Path>,
    ) -> Result<(usize, bool), String> {
        let root = root_dir.as_ref().to_path_buf();
        if self.root_dir.is_none() {
            self.root_dir = Some(root.clone());
        }
        let mut added = 0usize;
        let mut changed = false;
        let manifest_path = root.join("manifest.json");
        if manifest_path.is_file() {
            let raw = std::fs::read_to_string(&manifest_path)
                .map_err(|e| format!("Failed reading {}: {e}", manifest_path.display()))?;
            let entries = parse_manifest_entries(&raw)
                .map_err(|e| format!("Invalid {}: {e}", manifest_path.display()))?;
            for (k, entry) in entries {
                let record = ManifestRecord {
                    entry,
                    root_dir: root.clone(),
                };
                if self.insert_manifest_record(k.to_lowercase(), record) {
                    changed = true;
                }
                added += 1;
            }
        } else if root.is_dir() {
            // Also scan one-level subdirectories (`user/<asset_id>/manifest.json`)
            if let Ok(rd) = std::fs::read_dir(&root) {
                for sub in rd.flatten() {
                    let sub_path = sub.path();
                    let sub_manifest = sub_path.join("manifest.json");
                    if sub_path.is_dir() && sub_manifest.is_file() {
                        let raw = std::fs::read_to_string(&sub_manifest).map_err(|e| {
                            format!("Failed reading {}: {e}", sub_manifest.display())
                        })?;
                        let entries = parse_manifest_entries(&raw)
                            .map_err(|e| format!("Invalid {}: {e}", sub_manifest.display()))?;
                        for (k, entry) in entries {
                            let record = ManifestRecord {
                                entry,
                                root_dir: sub_path.clone(),
                            };
                            if self.insert_manifest_record(k.to_lowercase(), record) {
                                changed = true;
                            }
                            added += 1;
                        }
                    }
                }
            }
        }
        Ok((added, changed))
    }

    /// Merge another asset directory (containing `manifest.json` or `*/manifest.json`) into this registry.
    pub fn add_asset_root(&mut self, root_dir: impl AsRef<Path>) -> Result<usize, String> {
        let (added, _changed) = self.add_asset_root_with_change_flag(root_dir)?;
        Ok(added)
    }

    /// Number of fixture symbols registered in loaded manifests.
    pub fn manifest_len(&self) -> usize {
        self.manifest.len()
    }

    fn resolve_custom_glb(
        &mut self,
        custom_path: &str,
    ) -> Option<(LoadedGlbAsset, [f32; 3], Vec<String>)> {
        let trimmed = custom_path.trim();
        if trimmed.is_empty() {
            return None;
        }
        let cache_key = format!("__custom_glb__::{trimmed}");
        if !self.cache.contains_key(&cache_key) {
            let candidate = Path::new(trimmed);
            if !candidate.is_absolute() && has_parent_dir_component(candidate) {
                self.cache.insert(cache_key.clone(), None);
                return None;
            }
            let full = if candidate.is_absolute() {
                candidate.to_path_buf()
            } else if let Some(ref root) = self.root_dir {
                match resolve_safe_relative_path(root, trimmed) {
                    Ok(p) => p,
                    Err(_) => {
                        self.cache.insert(cache_key.clone(), None);
                        return None;
                    }
                }
            } else {
                candidate.to_path_buf()
            };
            let loaded = load_3d_asset(&full).ok();
            self.cache.insert(cache_key.clone(), loaded);
        }
        let asset = self.cache.get(&cache_key)?.as_ref()?.clone();
        let size_m = asset.size_m;
        Some((asset, size_m, Vec::new()))
    }

    /// Try instantiating `MeshPart`s from `.glb` (manifest or `fx.custom_glb_path`), or return `None`.
    pub fn instantiate_fixture_parts(&mut self, fx: &FixtureIR) -> Option<Vec<MeshPart>> {
        let (asset, nominal_size_m, recolor_slots): (LoadedGlbAsset, [f32; 3], Vec<String>) =
            if let Some(ref custom_path) = fx.custom_glb_path {
                self.resolve_custom_glb(custom_path)?
            } else {
                let sym = fx.symbol_type.to_lowercase();
                let record = self.manifest.get(&sym)?.clone();
                if record.entry.generator.as_deref() == Some("parametric_rust") {
                    return None;
                }
                let glb_rel = record.entry.glb.as_deref()?.trim();
                if glb_rel.is_empty() {
                    return None;
                }
                if !self.cache.contains_key(&sym) {
                    let loaded = resolve_safe_relative_path(&record.root_dir, glb_rel)
                        .ok()
                        .and_then(|glb_path| load_glb_asset(&glb_path).ok());
                    self.cache.insert(sym.clone(), loaded);
                }
                let asset = self.cache.get(&sym)?.as_ref()?.clone();
                (
                    asset,
                    record.entry.native_size_m,
                    record.entry.recolor_slots,
                )
            };

        // Scale against manifest nominal dimensions so protruding sub-parts keep intended proportion.
        let ref_w = if nominal_size_m[0] > 0.05 {
            nominal_size_m[0]
        } else {
            asset.size_m[0]
        };
        let ref_d = if nominal_size_m[1] > 0.05 {
            nominal_size_m[1]
        } else {
            asset.size_m[1]
        };
        let ref_h = if nominal_size_m[2] > 0.05 {
            nominal_size_m[2]
        } else {
            asset.size_m[2]
        };
        let sx = (fx.width_m as f32).max(0.05) / ref_w.max(0.05);
        let sy = (fx.depth_m as f32).max(0.05) / ref_d.max(0.05);
        let sz = (fx.height_m as f32).max(0.02) / ref_h.max(0.02);
        let scale = Vec3::new(sx, sy, sz);
        let origin = Vec3::new(fx.loc_m[0] as f32, fx.loc_m[1] as f32, fx.loc_m[2] as f32);
        let (sr, cr) = (fx.rot_z_rad as f32).sin_cos();

        let mut out: Vec<MeshPart> = Vec::with_capacity(asset.primitives.len());
        for (p_idx, prim) in asset.primitives.iter().enumerate() {
            let mut mat = prim.material.clone();
            let slot_name = if mat.name.trim().is_empty() {
                format!("Asset_{p_idx}")
            } else {
                mat.name.clone()
            };
            if let Some([r, g, b]) = fx.fill_color {
                if recolor_slots
                    .iter()
                    .any(|slot| slot.eq_ignore_ascii_case(&slot_name))
                {
                    mat.base_color = [
                        (r as f32).clamp(0.0, 1.0),
                        (g as f32).clamp(0.0, 1.0),
                        (b as f32).clamp(0.0, 1.0),
                        mat.base_color[3],
                    ];
                }
            }
            apply_fixture_material_overrides(fx, &slot_name, &mut mat);
            let mut z_min = f32::INFINITY;
            let mut z_max = f32::NEG_INFINITY;
            let mut verts: Vec<Vertex> = Vec::with_capacity(prim.vertices.len());
            for v in &prim.vertices {
                let p = Vec3::from_array(v.pos) * scale;
                let wp = origin + Vec3::new(p.x * cr - p.y * sr, p.x * sr + p.y * cr, p.z);
                let n_raw = Vec3::new(v.normal[0] / sx, v.normal[1] / sy, v.normal[2] / sz);
                let wn = Vec3::new(
                    n_raw.x * cr - n_raw.y * sr,
                    n_raw.x * sr + n_raw.y * cr,
                    n_raw.z,
                )
                .normalize_or_zero();
                z_min = z_min.min(wp.z);
                z_max = z_max.max(wp.z);
                verts.push(Vertex {
                    pos: wp.to_array(),
                    normal: wn.to_array(),
                    uv: v.uv,
                });
            }
            let is_ceiling = matches!(
                fx.symbol_type.to_lowercase().as_str(),
                "recessed_light"
                    | "recessed_light_wet"
                    | "ceiling_light"
                    | "exhaust_fan"
                    | "ceiling_fan"
                    | "pendant_light"
                    | "chandelier"
                    | "chandelier_linear"
                    | "chandelier_round"
                    | "ceiling_flush_light"
                    | "smoke_detector"
                    | "hvac_supply_ceiling"
                    | "hvac_return_ceiling"
            );
            out.push(MeshPart {
                entity_id: fx.id.clone(),
                entity_kind: "fixture".to_string(),
                level_id: fx.level_id.clone(),
                sub_part: slot_name,
                is_roof_or_ceiling: is_ceiling,
                is_wall: false,
                z_min_m: z_min,
                z_max_m: z_max,
                material: mat,
                vertices: verts,
                indices: prim.indices.clone(),
            });
        }
        if out.is_empty() {
            None
        } else {
            Some(out)
        }
    }

    /// Instantiate a [`CustomAssetIR`] from disk relative to `root_dir` or absolute path.
    pub fn instantiate_custom_asset(&self, item: &CustomAssetIR) -> Result<Vec<MeshPart>, String> {
        let p = Path::new(&item.path);
        if !p.is_absolute() && has_parent_dir_component(p) {
            return Err(format!("Unsafe custom asset path '{}'", item.path));
        }
        let full = if p.is_absolute() {
            p.to_path_buf()
        } else if let Some(ref root) = self.root_dir {
            resolve_safe_relative_path(root, &item.path)?
        } else {
            p.to_path_buf()
        };
        let asset = load_glb_asset(&full)?;
        let origin = Vec3::new(
            item.loc_m[0] as f32,
            item.loc_m[1] as f32,
            item.loc_m[2] as f32,
        );
        let scale = Vec3::new(
            item.scale[0] as f32,
            item.scale[1] as f32,
            item.scale[2] as f32,
        );
        let (sr, cr) = (item.rot_z_rad as f32).sin_cos();

        let mut parts = Vec::with_capacity(asset.primitives.len());
        for (idx, prim) in asset.primitives.iter().enumerate() {
            let mut z_min = f32::INFINITY;
            let mut z_max = f32::NEG_INFINITY;
            let mut verts = Vec::with_capacity(prim.vertices.len());
            for v in &prim.vertices {
                let p = Vec3::from_array(v.pos) * scale;
                let wp = origin + Vec3::new(p.x * cr - p.y * sr, p.x * sr + p.y * cr, p.z);
                let wn = Vec3::new(
                    v.normal[0] * cr - v.normal[1] * sr,
                    v.normal[0] * sr + v.normal[1] * cr,
                    v.normal[2],
                )
                .normalize_or_zero();
                z_min = z_min.min(wp.z);
                z_max = z_max.max(wp.z);
                verts.push(Vertex {
                    pos: wp.to_array(),
                    normal: wn.to_array(),
                    uv: v.uv,
                });
            }
            parts.push(MeshPart {
                entity_id: item.id.clone(),
                entity_kind: "custom_asset".to_string(),
                level_id: String::new(),
                sub_part: format!("Custom_{idx}"),
                is_roof_or_ceiling: false,
                is_wall: false,
                z_min_m: z_min,
                z_max_m: z_max,
                material: prim.material.clone(),
                vertices: verts,
                indices: prim.indices.clone(),
            });
        }
        Ok(parts)
    }
}

fn gltf_to_zup(v: [f32; 3]) -> [f32; 3] {
    [v[0], -v[2], v[1]]
}

fn read_u32_le(bytes: &[u8], off: usize) -> Option<u32> {
    let slice: [u8; 4] = bytes.get(off..off + 4)?.try_into().ok()?;
    Some(u32::from_le_bytes(slice))
}

fn read_f32_le(bytes: &[u8], off: usize) -> Option<f32> {
    let slice: [u8; 4] = bytes.get(off..off + 4)?.try_into().ok()?;
    Some(f32::from_le_bytes(slice))
}

fn accessor_slice<'a>(
    doc: &Value,
    bin: &'a [u8],
    acc_idx: usize,
) -> Option<(&'a [u8], usize, usize, u32)> {
    let acc = doc.get("accessors")?.get(acc_idx)?;
    let bv_idx = acc.get("bufferView")?.as_u64()? as usize;
    let bv = doc.get("bufferViews")?.get(bv_idx)?;
    let bv_off = bv.get("byteOffset").and_then(Value::as_u64).unwrap_or(0) as usize;
    let acc_off = acc.get("byteOffset").and_then(Value::as_u64).unwrap_or(0) as usize;
    let count = acc.get("count")?.as_u64()? as usize;
    let comp_type = acc.get("componentType")?.as_u64()? as u32;
    let type_str = acc.get("type")?.as_str()?;

    let comps = match type_str {
        "SCALAR" => 1usize,
        "VEC2" => 2usize,
        "VEC3" => 3usize,
        "VEC4" => 4usize,
        _ => return None,
    };
    let elem_size = match comp_type {
        5121 | 5120 => 1usize,
        5123 | 5122 => 2usize,
        5125 | 5126 => 4usize,
        _ => return None,
    };
    let default_stride = comps * elem_size;
    let stride = bv
        .get("byteStride")
        .and_then(Value::as_u64)
        .map_or(default_stride, |s| s as usize);
    let start = bv_off + acc_off;
    let needed = if count == 0 {
        0
    } else {
        (count - 1) * stride + default_stride
    };
    let end = start + needed;
    if end > bin.len() {
        return None;
    }
    Some((&bin[start..end], count, stride, comp_type))
}

/// Decode a binary `.glb` file into normalized Z-up meters (bottom-center `[0, 0, 0]`).
pub fn load_glb_asset(path: &Path) -> Result<LoadedGlbAsset, String> {
    let raw = read_bounded_bytes(path, MAX_ASSET_FILE_BYTES)?;
    parse_glb_bytes(&raw)
}

/// Per-slot PBR material metadata discovered on an imported `.glb`/`.gltf`/`.obj` asset.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct AssetMaterialSlotInfo {
    /// Material or `usemtl` slot name.
    pub name: String,
    /// Display sRGB base color `[r, g, b, a]`.
    pub base_color_srgb: [f32; 4],
    /// PBR roughness in `0.0..=1.0`.
    pub roughness: f32,
    /// PBR metallic in `0.0..=1.0`.
    pub metallic: f32,
    /// Procedural style tag (e.g. `"wood_fine"`, `"fabric_woven"`, `"porcelain"`).
    pub style: String,
    /// Optional albedo texture path/key resolved during `.mtl`/glTF parsing.
    #[serde(default)]
    pub albedo_texture: Option<String>,
}

fn default_crease_detail() -> f32 {
    1.0
}

/// Transform & scaling options applied when inspecting or converting an imported `.obj`/`.glb` model.
#[derive(Clone, Debug, PartialEq, Deserialize)]
pub struct AssetImportOptions {
    /// Linear unit multiplier to meters (e.g. `0.01` for cm, `0.0254` for inches; default `1.0`).
    #[serde(default)]
    pub unit_scale: Option<f32>,
    /// True if raw coordinates are already Z-up instead of glTF/OBJ Y-up.
    #[serde(default)]
    pub z_up_input: bool,
    /// Optional X rotation in **degrees** around horizontal axis before bounding normalization.
    #[serde(default)]
    pub rotate_x_deg: f32,
    /// Optional Y rotation in **degrees** around depth axis before bounding normalization.
    #[serde(default)]
    pub rotate_y_deg: f32,
    /// Optional Z rotation in **degrees** around vertical axis before bounding normalization.
    #[serde(default)]
    pub rotate_z_deg: f32,
    /// Optional target bounding box `[width, depth, height]` in **meters**.
    #[serde(default)]
    pub target_size_m: Option<[f32; 3]>,
    /// Optional maximum triangle budget for spatial vertex-clustering simplification.
    #[serde(default)]
    pub max_triangles: Option<usize>,
    /// Detail factor (`0.0..=2.0`, default `1.0`) controlling projected 2D interior crease density.
    #[serde(default = "default_crease_detail")]
    pub crease_detail: f32,
    /// Optional case-insensitive mapping from imported slot name to canonical material slot name.
    #[serde(default)]
    pub material_slot_map: HashMap<String, String>,
}

impl Default for AssetImportOptions {
    fn default() -> Self {
        Self {
            unit_scale: None,
            z_up_input: false,
            rotate_x_deg: 0.0,
            rotate_y_deg: 0.0,
            rotate_z_deg: 0.0,
            target_size_m: None,
            max_triangles: None,
            crease_detail: 1.0,
            material_slot_map: HashMap::new(),
        }
    }
}

/// Summary metrics computed for an imported `.glb`, `.gltf`, or `.obj` 3D asset.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct AssetInspection {
    /// Bounding box dimensions `[width, depth, height]` in **meters** (Z-up).
    pub size_m: [f32; 3],
    /// Counter-clockwise 2D convex hull footprint points `[x, y]` in **meters** centered on origin.
    pub silhouette_2d_m: Vec<[f32; 2]>,
    /// Deterministic 64-bit FNV-1a geometry hash hex string for Blender sync delta detection.
    pub mesh_hash: String,
    /// Total triangle count across all decoded mesh primitives.
    pub triangle_count: usize,
    /// Discovered PBR material slots (useful for per-part editing in EstiSketch).
    #[serde(default)]
    pub material_slots: Vec<AssetMaterialSlotInfo>,
    /// Normalized `[-0.5, 0.5]` 2D plan outline polygon in Y-down architectural coordinates.
    #[serde(default)]
    pub symbol_2d_outer: Vec<[f32; 2]>,
    /// Normalized `[-0.5, 0.5]` 2D interior crease strokes in Y-down architectural coordinates.
    #[serde(default)]
    pub symbol_2d_creases: Vec<[[f32; 2]; 2]>,
}

/// Parse standalone JSON `.gltf` file with data-URI or relative `.bin` buffer into Z-up meters.
pub fn load_gltf_file(path: &Path) -> Result<LoadedGlbAsset, String> {
    let raw = read_bounded_string(path, MAX_ASSET_FILE_BYTES)?;
    let doc: Value = serde_json::from_str(&raw).map_err(|e| format!("Invalid glTF JSON: {e}"))?;
    let base_dir = path.parent().unwrap_or_else(|| Path::new("."));
    let bin = load_first_gltf_buffer(&doc, base_dir)?;
    decode_gltf_doc(&doc, &bin)
}

/// Load a `.glb`, `.gltf`, or Wavefront `.obj` (`.mtl`-aware) 3D model into normalized Z-up meters.
pub fn load_3d_asset(path: &Path) -> Result<LoadedGlbAsset, String> {
    load_3d_asset_with_options(path, &AssetImportOptions::default())
}

/// Load a `.glb`, `.gltf`, or `.obj` model applying `opts` (unit scale, axis up, Z rotation, target size).
pub fn load_3d_asset_with_options(
    path: &Path,
    opts: &AssetImportOptions,
) -> Result<LoadedGlbAsset, String> {
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .map(str::to_lowercase)
        .unwrap_or_default();
    let mut asset = match ext.as_str() {
        "glb" => load_glb_asset(path)?,
        "gltf" => load_gltf_file(path)?,
        "obj" => {
            let raw = read_bounded_bytes(path, MAX_ASSET_FILE_BYTES)?;
            load_obj_bytes_with_mtl(&raw, path.parent(), opts.z_up_input)?
        }
        other => {
            return Err(format!(
                "Unsupported 3D asset format '.{other}' (expected .glb, .gltf, or .obj)"
            ))
        }
    };
    if ext != "obj" && opts.z_up_input {
        for prim in &mut asset.primitives {
            for v in &mut prim.vertices {
                v.pos = [v.pos[0], v.pos[2], -v.pos[1]];
                v.normal = [v.normal[0], v.normal[2], -v.normal[1]];
            }
        }
    }
    apply_import_options(&mut asset, opts);
    Ok(asset)
}

/// Parse Wavefront `.obj` bytes (Y-up meters) into normalized bottom-centered Z-up meters.
pub fn load_obj_bytes(raw: &[u8]) -> Result<LoadedGlbAsset, String> {
    load_obj_bytes_with_mtl(raw, None, false)
}

#[derive(Clone, Debug)]
struct ParsedMtlDef {
    name: String,
    base_color: [f32; 4],
    roughness: f32,
    metallic: f32,
    transparent: bool,
    map_kd: Option<String>,
}

impl Default for ParsedMtlDef {
    fn default() -> Self {
        Self {
            name: "ImportedObj".to_string(),
            base_color: [0.85, 0.84, 0.82, 1.0],
            roughness: 0.55,
            metallic: 0.0,
            transparent: false,
            map_kd: None,
        }
    }
}

fn parse_mtl_library(path: &Path, out: &mut HashMap<String, ParsedMtlDef>) {
    let Ok(raw) = read_bounded_string(path, MAX_ASSET_FILE_BYTES) else {
        return;
    };
    let mut current: Option<ParsedMtlDef> = None;
    let base_dir = path.parent();
    for line in raw.lines() {
        let trimmed = line.split('#').next().unwrap_or("").trim();
        if trimmed.is_empty() {
            continue;
        }
        let mut parts = trimmed.split_whitespace();
        let Some(tag) = parts.next() else {
            continue;
        };
        match tag {
            "newmtl" => {
                if let Some(prev) = current.take() {
                    out.insert(prev.name.clone(), prev);
                }
                let name = parts.collect::<Vec<_>>().join(" ").trim().to_string();
                let mat_name = if name.is_empty() {
                    "Material".to_string()
                } else {
                    name
                };
                current = Some(ParsedMtlDef {
                    name: mat_name,
                    ..ParsedMtlDef::default()
                });
            }
            "Kd" => {
                if let Some(cur) = current.as_mut() {
                    let nums: Vec<f32> = parts.filter_map(|p| p.parse::<f32>().ok()).collect();
                    if nums.len() >= 3 {
                        cur.base_color[0] = nums[0].clamp(0.0, 1.0);
                        cur.base_color[1] = nums[1].clamp(0.0, 1.0);
                        cur.base_color[2] = nums[2].clamp(0.0, 1.0);
                    }
                }
            }
            "Pr" => {
                if let Some(cur) = current.as_mut() {
                    if let Some(v) = parts.next().and_then(|p| p.parse::<f32>().ok()) {
                        cur.roughness = v.clamp(0.04, 1.0);
                    }
                }
            }
            "Ns" => {
                if let Some(cur) = current.as_mut() {
                    if let Some(ns) = parts.next().and_then(|p| p.parse::<f32>().ok()) {
                        cur.roughness = (2.0 / (ns.max(0.0) + 2.0)).sqrt().clamp(0.06, 0.96);
                    }
                }
            }
            "Pm" => {
                if let Some(cur) = current.as_mut() {
                    if let Some(v) = parts.next().and_then(|p| p.parse::<f32>().ok()) {
                        cur.metallic = v.clamp(0.0, 1.0);
                    }
                }
            }
            "d" => {
                if let Some(cur) = current.as_mut() {
                    if let Some(a) = parts.next().and_then(|p| p.parse::<f32>().ok()) {
                        cur.base_color[3] = a.clamp(0.05, 1.0);
                        if cur.base_color[3] < 0.99 {
                            cur.transparent = true;
                        }
                    }
                }
            }
            "Tr" => {
                if let Some(cur) = current.as_mut() {
                    if let Some(tr) = parts.next().and_then(|p| p.parse::<f32>().ok()) {
                        cur.base_color[3] = (1.0 - tr).clamp(0.05, 1.0);
                        if cur.base_color[3] < 0.99 {
                            cur.transparent = true;
                        }
                    }
                }
            }
            "map_Kd" => {
                if let Some(cur) = current.as_mut() {
                    let raw_tok = parts.collect::<Vec<_>>().join(" ");
                    let tex_rel = raw_tok.trim().replace('\\', "/");
                    if !tex_rel.is_empty() {
                        if let Some(dir) = base_dir {
                            if let Ok(cand) = resolve_safe_relative_path(dir, &tex_rel) {
                                if cand.is_file() {
                                    cur.map_kd = Some(cand.to_string_lossy().into_owned());
                                }
                            }
                        }
                    }
                }
            }
            _ => {}
        }
    }
    if let Some(last) = current.take() {
        out.insert(last.name.clone(), last);
    }
}

fn load_obj_bytes_with_mtl(
    raw: &[u8],
    base_dir: Option<&Path>,
    z_up_input: bool,
) -> Result<LoadedGlbAsset, String> {
    let text = String::from_utf8_lossy(raw);
    let mut positions: Vec<[f32; 3]> = Vec::new();
    let mut normals: Vec<[f32; 3]> = Vec::new();
    let mut uvs: Vec<[f32; 2]> = Vec::new();
    let mut mtl_defs: HashMap<String, ParsedMtlDef> = HashMap::new();

    struct Bucket {
        slot_name: String,
        verts: Vec<Vertex>,
        indices: Vec<u32>,
    }
    let mut buckets: Vec<Bucket> = Vec::new();
    let mut bucket_map: HashMap<String, usize> = HashMap::new();
    let mut active_slot = String::from("ImportedObj");
    let mut saw_usemtl = false;

    let conv_vec = |coords: [f32; 3]| -> [f32; 3] {
        if z_up_input {
            coords
        } else {
            gltf_to_zup(coords)
        }
    };

    for line in text.lines() {
        let trimmed = line.split('#').next().unwrap_or("").trim();
        if trimmed.is_empty() {
            continue;
        }
        let mut parts = trimmed.split_whitespace();
        let Some(tag) = parts.next() else {
            continue;
        };
        match tag {
            "mtllib" => {
                if let Some(dir) = base_dir {
                    let lib_name = parts.collect::<Vec<_>>().join(" ").trim().to_string();
                    if let Ok(mtl_path) = resolve_safe_relative_path(dir, &lib_name) {
                        parse_mtl_library(&mtl_path, &mut mtl_defs);
                    }
                }
            }
            "usemtl" => {
                let name = parts.collect::<Vec<_>>().join(" ").trim().to_string();
                if !name.is_empty() {
                    active_slot = name;
                    saw_usemtl = true;
                }
            }
            "g" | "o" => {
                if !saw_usemtl {
                    let gname = parts.collect::<Vec<_>>().join(" ").trim().to_string();
                    if !gname.is_empty() && buckets.is_empty() {
                        active_slot = gname;
                    }
                }
            }
            "v" => {
                let coords: Vec<f32> = parts.filter_map(|p| p.parse::<f32>().ok()).collect();
                if coords.len() >= 3 {
                    positions.push(conv_vec([coords[0], coords[1], coords[2]]));
                }
            }
            "vn" => {
                let coords: Vec<f32> = parts.filter_map(|p| p.parse::<f32>().ok()).collect();
                if coords.len() >= 3 {
                    normals.push(conv_vec([coords[0], coords[1], coords[2]]));
                }
            }
            "vt" => {
                let coords: Vec<f32> = parts.filter_map(|p| p.parse::<f32>().ok()).collect();
                if coords.len() >= 2 {
                    uvs.push([coords[0], coords[1]]);
                }
            }
            "f" => {
                let corners: Vec<(Option<usize>, Option<usize>, Option<usize>)> = parts
                    .map(|tok| {
                        parse_obj_face_vertex(tok, positions.len(), uvs.len(), normals.len())
                    })
                    .collect();
                if corners.len() < 3 {
                    continue;
                }
                let b_idx = if let Some(&idx) = bucket_map.get(&active_slot) {
                    idx
                } else {
                    let idx = buckets.len();
                    bucket_map.insert(active_slot.clone(), idx);
                    buckets.push(Bucket {
                        slot_name: active_slot.clone(),
                        verts: Vec::new(),
                        indices: Vec::new(),
                    });
                    idx
                };
                let bucket = &mut buckets[b_idx];
                for i in 1..(corners.len() - 1) {
                    let tri_refs = [corners[0], corners[i], corners[i + 1]];
                    let mut tri_pos = [[0.0f32; 3]; 3];
                    let mut valid = true;
                    for (k, (pi, _, _)) in tri_refs.iter().enumerate() {
                        if let Some(p_idx) = pi.and_then(|idx| positions.get(idx)) {
                            tri_pos[k] = *p_idx;
                        } else {
                            valid = false;
                            break;
                        }
                    }
                    if !valid {
                        continue;
                    }
                    let face_n = (Vec3::from_array(tri_pos[1]) - Vec3::from_array(tri_pos[0]))
                        .cross(Vec3::from_array(tri_pos[2]) - Vec3::from_array(tri_pos[0]))
                        .normalize_or_zero()
                        .to_array();
                    for (k, &(_, ti, ni)) in tri_refs.iter().enumerate() {
                        let p = tri_pos[k];
                        let n = ni
                            .and_then(|idx| normals.get(idx))
                            .copied()
                            .unwrap_or(face_n);
                        let uv = ti
                            .and_then(|idx| uvs.get(idx))
                            .copied()
                            .unwrap_or([p[0], p[1]]);
                        let idx = bucket.verts.len() as u32;
                        bucket.verts.push(Vertex {
                            pos: p,
                            normal: n,
                            uv,
                        });
                        bucket.indices.push(idx);
                    }
                }
            }
            _ => {}
        }
    }

    let primitives: Vec<LoadedGlbPrimitive> = buckets
        .into_iter()
        .filter(|b| !b.verts.is_empty() && !b.indices.is_empty())
        .map(|b| {
            let def = mtl_defs.get(&b.slot_name);
            let name = b.slot_name.clone();
            let base_color = def.map_or([0.85, 0.84, 0.82, 1.0], |m| m.base_color);
            let roughness = def.map_or(0.55, |m| m.roughness);
            let metallic = def.map_or(0.0, |m| m.metallic);
            let transparent = def.is_some_and(|m| m.transparent);
            let albedo_texture = def.and_then(|m| m.map_kd.clone());
            let style = infer_style_from_slot_name(&name, metallic, roughness, transparent);
            let transmission = if style == MaterialStyle::Glass && transparent {
                (1.0 - base_color[3]).clamp(0.5, 0.95)
            } else {
                0.0
            };
            LoadedGlbPrimitive {
                material: MaterialDef {
                    name,
                    base_color,
                    roughness,
                    metallic,
                    style,
                    pattern_scale: 1.0,
                    pattern_rotation_deg: 0.0,
                    transparent,
                    albedo_texture,
                    transmission,
                    ..MaterialDef::default()
                },
                vertices: b.verts,
                indices: b.indices,
            }
        })
        .collect();

    if primitives.is_empty() {
        return Err("OBJ contained no valid triangle faces".to_string());
    }
    Ok(normalize_asset_primitives(primitives))
}

fn simplify_primitive_grid(prim: &LoadedGlbPrimitive, cell_size: f32) -> LoadedGlbPrimitive {
    if prim.indices.len() < 3 || cell_size <= 1e-6 {
        return prim.clone();
    }
    let inv_cell = 1.0 / cell_size;
    type VertexAccum = ([f64; 3], [f64; 3], [f64; 2], f64);
    let mut cell_to_idx: HashMap<[i32; 3], u32> = HashMap::new();
    let mut accum: Vec<VertexAccum> = Vec::new();
    let mut remap: Vec<u32> = Vec::with_capacity(prim.vertices.len());

    for v in &prim.vertices {
        let key = [
            (v.pos[0] * inv_cell).round() as i32,
            (v.pos[1] * inv_cell).round() as i32,
            (v.pos[2] * inv_cell).round() as i32,
        ];
        let out_idx = if let Some(&existing) = cell_to_idx.get(&key) {
            existing
        } else {
            let idx = accum.len() as u32;
            accum.push(([0.0; 3], [0.0; 3], [0.0; 2], 0.0));
            cell_to_idx.insert(key, idx);
            idx
        };
        let entry = &mut accum[out_idx as usize];
        entry.0[0] += f64::from(v.pos[0]);
        entry.0[1] += f64::from(v.pos[1]);
        entry.0[2] += f64::from(v.pos[2]);
        entry.1[0] += f64::from(v.normal[0]);
        entry.1[1] += f64::from(v.normal[1]);
        entry.1[2] += f64::from(v.normal[2]);
        entry.2[0] += f64::from(v.uv[0]);
        entry.2[1] += f64::from(v.uv[1]);
        entry.3 += 1.0;
        remap.push(out_idx);
    }

    let vertices: Vec<Vertex> = accum
        .into_iter()
        .map(|(p, n, uv, count)| {
            let inv = if count > 0.0 { 1.0 / count } else { 1.0 };
            let nrm = Vec3::new(
                (n[0] * inv) as f32,
                (n[1] * inv) as f32,
                (n[2] * inv) as f32,
            )
            .normalize_or_zero();
            Vertex {
                pos: [
                    (p[0] * inv) as f32,
                    (p[1] * inv) as f32,
                    (p[2] * inv) as f32,
                ],
                normal: nrm.to_array(),
                uv: [(uv[0] * inv) as f32, (uv[1] * inv) as f32],
            }
        })
        .collect();

    let mut indices = Vec::with_capacity(prim.indices.len());
    for tri in prim.indices.as_chunks::<3>().0 {
        let (Some(&a), Some(&b), Some(&c)) = (
            remap.get(tri[0] as usize),
            remap.get(tri[1] as usize),
            remap.get(tri[2] as usize),
        ) else {
            continue;
        };
        if a != b && b != c && c != a {
            indices.push(a);
            indices.push(b);
            indices.push(c);
        }
    }

    if indices.is_empty() {
        return prim.clone();
    }
    LoadedGlbPrimitive {
        material: prim.material.clone(),
        vertices,
        indices,
    }
}

/// Simplify `asset` in place toward `max_triangles` using per-primitive vertex clustering.
fn simplify_loaded_asset(asset: &mut LoadedGlbAsset, max_triangles: usize) {
    let target = max_triangles.max(12);
    let current_tris: usize = asset.primitives.iter().map(|p| p.indices.len() / 3).sum();
    if current_tris <= target {
        return;
    }

    let max_dim = asset.size_m[0]
        .max(asset.size_m[1])
        .max(asset.size_m[2])
        .max(0.05);
    let init_divs = (target as f32).sqrt().clamp(4.0, 128.0);
    let mut cell = max_dim / init_divs;
    let mut best = asset.primitives.clone();
    let mut best_tris = current_tris;

    for _iter in 0..8 {
        let candidate: Vec<LoadedGlbPrimitive> = asset
            .primitives
            .iter()
            .map(|p| simplify_primitive_grid(p, cell))
            .collect();
        let cand_tris: usize = candidate.iter().map(|p| p.indices.len() / 3).sum();
        if cand_tris > 0 && cand_tris < best_tris {
            best = candidate;
            best_tris = cand_tris;
        }
        if best_tris <= target {
            break;
        }
        let scale = (best_tris as f32 / target as f32).sqrt().clamp(1.25, 2.5);
        cell *= scale;
    }

    if best_tris < current_tris {
        *asset = normalize_asset_primitives(best);
    }
}

fn apply_import_options(asset: &mut LoadedGlbAsset, opts: &AssetImportOptions) {
    let unit_s = opts.unit_scale.unwrap_or(1.0).clamp(0.0001, 1000.0);
    let need_rot = opts.rotate_x_deg.abs() > 1e-4
        || opts.rotate_y_deg.abs() > 1e-4
        || opts.rotate_z_deg.abs() > 1e-4;
    let need_unit = (unit_s - 1.0).abs() > 1e-5;

    if need_rot || need_unit {
        let rot = Mat3::from_rotation_z(opts.rotate_z_deg.to_radians())
            * Mat3::from_rotation_y(opts.rotate_y_deg.to_radians())
            * Mat3::from_rotation_x(opts.rotate_x_deg.to_radians());
        for prim in &mut asset.primitives {
            for v in &mut prim.vertices {
                let mut p = Vec3::from_array(v.pos) * unit_s;
                let mut n = Vec3::from_array(v.normal);
                if need_rot {
                    p = rot * p;
                    n = (rot * n).normalize_or_zero();
                }
                v.pos = p.to_array();
                v.normal = n.to_array();
            }
        }
        *asset = normalize_asset_primitives(std::mem::take(&mut asset.primitives));
    }

    if let Some([tw, td, th]) = opts.target_size_m {
        let sx = (tw.max(0.02)) / asset.size_m[0].max(0.02);
        let sy = (td.max(0.02)) / asset.size_m[1].max(0.02);
        let sz = (th.max(0.02)) / asset.size_m[2].max(0.02);
        if (sx - 1.0).abs() > 1e-4 || (sy - 1.0).abs() > 1e-4 || (sz - 1.0).abs() > 1e-4 {
            for prim in &mut asset.primitives {
                for v in &mut prim.vertices {
                    v.pos = [v.pos[0] * sx, v.pos[1] * sy, v.pos[2] * sz];
                    v.normal = Vec3::new(v.normal[0] / sx, v.normal[1] / sy, v.normal[2] / sz)
                        .normalize_or_zero()
                        .to_array();
                }
            }
            *asset = normalize_asset_primitives(std::mem::take(&mut asset.primitives));
        }
    }

    if let Some(max_tris) = opts.max_triangles {
        simplify_loaded_asset(asset, max_tris);
    }

    if !opts.material_slot_map.is_empty() {
        let lower_map: HashMap<String, String> = opts
            .material_slot_map
            .iter()
            .filter_map(|(k, v)| {
                let tk = k.trim().to_lowercase();
                let tv = v.trim().to_string();
                (!tk.is_empty() && !tv.is_empty()).then_some((tk, tv))
            })
            .collect();
        if !lower_map.is_empty() {
            for prim in &mut asset.primitives {
                let key = prim.material.name.trim().to_lowercase();
                if let Some(mapped) = lower_map.get(&key) {
                    prim.material.name = mapped.clone();
                    prim.material.style = infer_style_from_slot_name(
                        mapped,
                        prim.material.metallic,
                        prim.material.roughness,
                        prim.material.transparent,
                    );
                }
            }
        }
    }
}

/// Compute a counter-clockwise 2D convex hull footprint `[x, y]` in **meters** for `asset`.
pub fn compute_asset_silhouette_2d(asset: &LoadedGlbAsset) -> Vec<[f32; 2]> {
    let mut pts: Vec<Vec2> = Vec::new();
    for prim in &asset.primitives {
        for v in &prim.vertices {
            // Snap to mm grid to deduplicate dense organic meshes rapidly
            let x = (v.pos[0] * 1000.0).round() * 0.001;
            let y = (v.pos[1] * 1000.0).round() * 0.001;
            pts.push(Vec2::new(x, y));
        }
    }
    if pts.len() < 3 {
        let hw = 0.5 * asset.size_m[0].max(0.1);
        let hd = 0.5 * asset.size_m[1].max(0.1);
        return vec![[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]];
    }
    pts.sort_by(|a, b| a.x.total_cmp(&b.x).then_with(|| a.y.total_cmp(&b.y)));
    pts.dedup_by(|a, b| (*a - *b).length_squared() <= 1e-6);
    if pts.len() < 3 {
        let hw = 0.5 * asset.size_m[0].max(0.1);
        let hd = 0.5 * asset.size_m[1].max(0.1);
        return vec![[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]];
    }

    let cross2 = |o: Vec2, a: Vec2, b: Vec2| -> f32 {
        (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x)
    };
    let mut lower: Vec<Vec2> = Vec::new();
    for &p in &pts {
        while lower.len() >= 2 && cross2(lower[lower.len() - 2], lower[lower.len() - 1], p) <= 0.0 {
            lower.pop();
        }
        lower.push(p);
    }
    let mut upper: Vec<Vec2> = Vec::new();
    for &p in pts.iter().rev() {
        while upper.len() >= 2 && cross2(upper[upper.len() - 2], upper[upper.len() - 1], p) <= 0.0 {
            upper.pop();
        }
        upper.push(p);
    }
    lower.pop();
    upper.pop();
    lower.extend(upper);
    if lower.len() < 3 {
        let hw = 0.5 * asset.size_m[0].max(0.1);
        let hd = 0.5 * asset.size_m[1].max(0.1);
        return vec![[-hw, -hd], [hw, -hd], [hw, hd], [-hw, hd]];
    }
    lower.into_iter().map(|p| [p.x, p.y]).collect()
}

/// Extract normalized `[-0.5, 0.5]` 2D outline polygon and top-down architectural crease segments.
///
/// Maps 3D `(x_m, y_m)` to 2D Y-down architectural plan `(x / W, -y / D)` matching `render_fixtures.py`.
pub fn compute_asset_symbol_2d(asset: &LoadedGlbAsset) -> (Vec<[f32; 2]>, Vec<[[f32; 2]; 2]>) {
    compute_asset_symbol_2d_with_detail(asset, 1.0)
}

/// Extract normalized `[-0.5, 0.5]` 2D outline and creases scaled by `crease_detail` (`0.0..=2.0`).
///
/// Maps 3D `(x_m, y_m)` to 2D Y-down architectural plan `(x / W, -y / D)` matching `render_fixtures.py`.
pub fn compute_asset_symbol_2d_with_detail(
    asset: &LoadedGlbAsset,
    crease_detail: f32,
) -> (Vec<[f32; 2]>, Vec<[[f32; 2]; 2]>) {
    let detail = crease_detail.clamp(0.0, 2.0);
    let w = asset.size_m[0].max(0.05);
    let d = asset.size_m[1].max(0.05);
    let norm_pt =
        |p: [f32; 2]| -> [f32; 2] { [(p[0] / w).clamp(-0.5, 0.5), (-p[1] / d).clamp(-0.5, 0.5)] };

    let hull = compute_asset_silhouette_2d(asset);
    let outer: Vec<[f32; 2]> = hull.into_iter().map(norm_pt).collect();
    if detail <= 0.02 {
        return (outer, Vec::new());
    }

    // Collect top-facing / dihedral feature edges projected onto plan XY
    let q3 = |v: Vec3| -> [i32; 3] {
        [
            (v.x * 500.0).round() as i32,
            (v.y * 500.0).round() as i32,
            (v.z * 500.0).round() as i32,
        ]
    };
    type EdgeKey = ([i32; 3], [i32; 3]);
    let mut edge_faces: HashMap<EdgeKey, Vec<(Vec3, Vec2, Vec2)>> = HashMap::new();
    for prim in &asset.primitives {
        for tri in prim.indices.as_chunks::<3>().0 {
            let (i0, i1, i2) = (tri[0] as usize, tri[1] as usize, tri[2] as usize);
            let (Some(v0), Some(v1), Some(v2)) = (
                prim.vertices.get(i0),
                prim.vertices.get(i1),
                prim.vertices.get(i2),
            ) else {
                continue;
            };
            let p0 = Vec3::from_array(v0.pos);
            let p1 = Vec3::from_array(v1.pos);
            let p2 = Vec3::from_array(v2.pos);
            let fn_raw = (p1 - p0).cross(p2 - p0);
            if fn_raw.length_squared() <= 1e-10 {
                continue;
            }
            let fn_n = fn_raw.normalize();
            let pairs = [(p0, p1), (p1, p2), (p2, p0)];
            for (pa, pb) in pairs {
                let ka = q3(pa);
                let kb = q3(pb);
                let key = if ka <= kb { (ka, kb) } else { (kb, ka) };
                edge_faces.entry(key).or_default().push((
                    fn_n,
                    Vec2::new(pa.x, pa.y),
                    Vec2::new(pb.x, pb.y),
                ));
            }
        }
    }

    let mut segs: Vec<(f32, [[f32; 2]; 2])> = Vec::new();
    let mut seen_2d: HashSet<([i32; 2], [i32; 2])> = HashSet::new();
    let q2 = |p: [f32; 2]| -> [i32; 2] {
        [(p[0] * 120.0).round() as i32, (p[1] * 120.0).round() as i32]
    };
    let angle_deg = (55.0 - 18.5 * detail).clamp(15.0, 65.0);
    let cos_thresh = angle_deg.to_radians().cos();
    let max_segs = (48.0 * detail).round().clamp(4.0, 120.0) as usize;

    for faces in edge_faces.values() {
        let is_crease = if faces.len() == 1 {
            faces[0].0.z.abs() > 0.35
        } else {
            let n0 = faces[0].0;
            faces
                .iter()
                .skip(1)
                .any(|(n, _, _)| n0.dot(*n) < cos_thresh)
                && faces.iter().any(|(n, _, _)| n.z > 0.15)
        };
        if !is_crease {
            continue;
        }
        let (_, a2, b2) = faces[0];
        let na = norm_pt([a2.x, a2.y]);
        let nb = norm_pt([b2.x, b2.y]);
        let len_sq = (nb[0] - na[0]).powi(2) + (nb[1] - na[1]).powi(2);
        if len_sq < 0.0025 {
            continue;
        }
        let qa = q2(na);
        let qb = q2(nb);
        if qa == qb {
            continue;
        }
        let seg_key = if qa <= qb { (qa, qb) } else { (qb, qa) };
        if seen_2d.insert(seg_key) {
            segs.push((len_sq, [na, nb]));
        }
    }
    segs.sort_by(|a, b| b.0.total_cmp(&a.0));
    segs.truncate(max_segs);
    let creases: Vec<[[f32; 2]; 2]> = segs.into_iter().map(|(_, s)| s).collect();
    (outer, creases)
}

/// Compute a deterministic 64-bit FNV-1a hash over `asset` vertex geometry and index count.
pub fn compute_asset_mesh_hash(asset: &LoadedGlbAsset) -> String {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    let prime: u64 = 0x0100_0000_01b3;
    let feed = |h: &mut u64, bytes: &[u8]| {
        for &b in bytes {
            *h ^= u64::from(b);
            *h = h.wrapping_mul(prime);
        }
    };
    let tri_count: usize = asset.primitives.iter().map(|p| p.indices.len() / 3).sum();
    feed(&mut hash, &(tri_count as u64).to_le_bytes());
    for prim in &asset.primitives {
        feed(&mut hash, &(prim.vertices.len() as u64).to_le_bytes());
        for v in &prim.vertices {
            for c in v.pos {
                let q = (c * 1000.0).round() as i32;
                feed(&mut hash, &q.to_le_bytes());
            }
        }
    }
    format!("{hash:016x}")
}

/// Summarize bounds, 2D hull, normalized 2D symbol, material slots, and triangle count.
pub fn inspect_loaded_asset(asset: &LoadedGlbAsset) -> AssetInspection {
    inspect_loaded_asset_with_detail(asset, 1.0)
}

/// Summarize an asset using `crease_detail` (`0.0..=2.0`) for its projected 2D crease lines.
pub fn inspect_loaded_asset_with_detail(
    asset: &LoadedGlbAsset,
    crease_detail: f32,
) -> AssetInspection {
    let triangle_count = asset.primitives.iter().map(|p| p.indices.len() / 3).sum();
    let (symbol_2d_outer, symbol_2d_creases) =
        compute_asset_symbol_2d_with_detail(asset, crease_detail);
    let mut seen_slots: HashSet<String> = HashSet::new();
    let mut material_slots = Vec::new();
    for (idx, prim) in asset.primitives.iter().enumerate() {
        let name = if prim.material.name.trim().is_empty() {
            format!("Slot_{idx}")
        } else {
            prim.material.name.clone()
        };
        if seen_slots.insert(name.to_lowercase()) {
            material_slots.push(AssetMaterialSlotInfo {
                name,
                base_color_srgb: prim.material.base_color,
                roughness: prim.material.roughness,
                metallic: prim.material.metallic,
                style: prim.material.style.as_str().to_string(),
                albedo_texture: prim.material.albedo_texture.clone(),
            });
        }
    }
    AssetInspection {
        size_m: asset.size_m,
        silhouette_2d_m: compute_asset_silhouette_2d(asset),
        mesh_hash: compute_asset_mesh_hash(asset),
        triangle_count,
        material_slots,
        symbol_2d_outer,
        symbol_2d_creases,
    }
}

/// Inspect a `.glb`, `.gltf`, or `.obj` file on disk without modifying files.
pub fn inspect_3d_asset_file(path: &Path) -> Result<AssetInspection, String> {
    let asset = load_3d_asset(path)?;
    Ok(inspect_loaded_asset(&asset))
}

/// Inspect a `.glb`, `.gltf`, or `.obj` file applying `opts` without modifying files.
pub fn inspect_3d_asset_with_options(
    path: &Path,
    opts: &AssetImportOptions,
) -> Result<AssetInspection, String> {
    let asset = load_3d_asset_with_options(path, opts)?;
    Ok(inspect_loaded_asset_with_detail(&asset, opts.crease_detail))
}

/// Load `.glb`/`.gltf`/`.obj` from `input_path`, write normalized `.glb` to `output_glb`, and return summary.
pub fn convert_3d_asset_to_glb(
    input_path: &Path,
    output_glb: &Path,
) -> Result<AssetInspection, String> {
    convert_3d_asset_to_glb_with_options(input_path, output_glb, &AssetImportOptions::default())
}

/// Load `.glb`/`.gltf`/`.obj` applying `opts`, export normalized `.glb`, and return full inspection.
pub fn convert_3d_asset_to_glb_with_options(
    input_path: &Path,
    output_glb: &Path,
    opts: &AssetImportOptions,
) -> Result<AssetInspection, String> {
    let asset = load_3d_asset_with_options(input_path, opts)?;
    let name = input_path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("custom_asset");
    let glb_bytes = export_loaded_asset_to_glb(&asset, name)?;
    if let Some(parent) = output_glb.parent() {
        std::fs::create_dir_all(parent)
            .map_err(|e| format!("Create dir {}: {e}", parent.display()))?;
    }
    std::fs::write(output_glb, glb_bytes)
        .map_err(|e| format!("Write {}: {e}", output_glb.display()))?;
    Ok(inspect_loaded_asset_with_detail(&asset, opts.crease_detail))
}

fn parse_obj_index(raw: &str, len: usize) -> Option<usize> {
    if raw.is_empty() {
        return None;
    }
    let idx: isize = raw.parse().ok()?;
    if idx > 0 {
        let z = (idx - 1) as usize;
        (z < len).then_some(z)
    } else if idx < 0 {
        let abs_i = idx.unsigned_abs();
        (abs_i <= len).then(|| len - abs_i)
    } else {
        None
    }
}

fn parse_obj_face_vertex(
    token: &str,
    pos_len: usize,
    uv_len: usize,
    norm_len: usize,
) -> (Option<usize>, Option<usize>, Option<usize>) {
    let mut parts = token.split('/');
    let pi = parts.next().and_then(|s| parse_obj_index(s, pos_len));
    let ti = parts.next().and_then(|s| parse_obj_index(s, uv_len));
    let ni = parts.next().and_then(|s| parse_obj_index(s, norm_len));
    (pi, ti, ni)
}

fn load_first_gltf_buffer(doc: &Value, base_dir: &Path) -> Result<Vec<u8>, String> {
    let Some(buffers) = doc.get("buffers").and_then(Value::as_array) else {
        return Ok(Vec::new());
    };
    let Some(first) = buffers.first() else {
        return Ok(Vec::new());
    };
    let Some(uri) = first.get("uri").and_then(Value::as_str) else {
        return Ok(Vec::new());
    };
    if let Some((_, b64_part)) = uri.split_once(";base64,") {
        if uri.starts_with("data:") {
            return decode_base64_bytes(b64_part);
        }
    }
    let rel = Path::new(uri);
    if rel.is_absolute()
        || rel
            .components()
            .any(|c| matches!(c, std::path::Component::ParentDir))
    {
        return Err(format!("Unsafe external glTF buffer URI '{uri}'"));
    }
    let buf_path = base_dir.join(rel);
    std::fs::read(&buf_path).map_err(|e| format!("Read buffer {}: {e}", buf_path.display()))
}

fn decode_base64_bytes(input: &str) -> Result<Vec<u8>, String> {
    let val_for = |b: u8| -> Option<u8> {
        match b {
            b'A'..=b'Z' => Some(b - b'A'),
            b'a'..=b'z' => Some(b - b'a' + 26),
            b'0'..=b'9' => Some(b - b'0' + 52),
            b'+' => Some(62),
            b'/' => Some(63),
            _ => None,
        }
    };
    let mut out: Vec<u8> = Vec::with_capacity((input.len() * 3) / 4);
    let mut buf: u32 = 0;
    let mut bits: u8 = 0;
    for b in input.bytes() {
        if b.is_ascii_whitespace() || b == b'=' {
            continue;
        }
        let v = val_for(b).ok_or_else(|| "Invalid base64 byte in glTF URI".to_string())?;
        buf = (buf << 6) | u32::from(v);
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push(((buf >> bits) & 0xFF) as u8);
        }
    }
    Ok(out)
}

fn normalize_asset_primitives(mut primitives: Vec<LoadedGlbPrimitive>) -> LoadedGlbAsset {
    let mut min_v = Vec3::splat(f32::INFINITY);
    let mut max_v = Vec3::splat(f32::NEG_INFINITY);
    for prim in &primitives {
        for v in &prim.vertices {
            let vp = Vec3::from_array(v.pos);
            min_v = min_v.min(vp);
            max_v = max_v.max(vp);
        }
    }
    if !min_v.is_finite() || !max_v.is_finite() {
        return LoadedGlbAsset {
            primitives,
            size_m: [0.05, 0.05, 0.05],
        };
    }
    let cx = 0.5 * (min_v.x + max_v.x);
    let cy = 0.5 * (min_v.y + max_v.y);
    let z0 = min_v.z;
    for prim in &mut primitives {
        for v in &mut prim.vertices {
            v.pos[0] -= cx;
            v.pos[1] -= cy;
            v.pos[2] -= z0;
        }
    }
    let ext = (max_v - min_v).max(Vec3::splat(0.05));
    LoadedGlbAsset {
        primitives,
        size_m: [ext.x, ext.y, ext.z],
    }
}

/// Parse binary `.glb` bytes into normalized Z-up primitives.
pub fn parse_glb_bytes(raw: &[u8]) -> Result<LoadedGlbAsset, String> {
    if raw.len() < 20 {
        return Err("GLB header truncated".to_string());
    }
    let magic = read_u32_le(raw, 0).ok_or("Missing GLB magic")?;
    let version = read_u32_le(raw, 4).ok_or("Missing GLB version")?;
    if magic != GLB_MAGIC || version != 2 {
        return Err(format!(
            "Unsupported GLB header magic={magic:#x} version={version}"
        ));
    }

    let mut pos = 12usize;
    let mut json_slice: Option<&[u8]> = None;
    let mut bin_slice: Option<&[u8]> = None;
    while pos + 8 <= raw.len() {
        let chunk_len = read_u32_le(raw, pos).ok_or("Bad chunk len")? as usize;
        let chunk_type = read_u32_le(raw, pos + 4).ok_or("Bad chunk type")?;
        let data_start = pos + 8;
        let data_end = data_start + chunk_len;
        if data_end > raw.len() {
            return Err("GLB chunk exceeds file length".to_string());
        }
        if chunk_type == CHUNK_JSON {
            json_slice = Some(&raw[data_start..data_end]);
        } else if chunk_type == CHUNK_BIN {
            bin_slice = Some(&raw[data_start..data_end]);
        }
        pos = data_end;
    }

    let doc: Value = serde_json::from_slice(json_slice.ok_or("Missing GLB JSON chunk")?)
        .map_err(|e| format!("Invalid GLB JSON: {e}"))?;
    let bin = bin_slice.unwrap_or(&[]);
    decode_gltf_doc(&doc, bin)
}

fn decode_gltf_doc(doc: &Value, bin: &[u8]) -> Result<LoadedGlbAsset, String> {
    let meshes = doc
        .get("meshes")
        .and_then(Value::as_array)
        .ok_or("GLB has no meshes")?;
    let mats = doc.get("materials").and_then(Value::as_array);

    let mut primitives = Vec::new();
    let mut min_v = Vec3::splat(f32::INFINITY);
    let mut max_v = Vec3::splat(f32::NEG_INFINITY);

    for mesh in meshes {
        let Some(prims) = mesh.get("primitives").and_then(Value::as_array) else {
            continue;
        };
        for prim in prims {
            let attrs = prim.get("attributes").and_then(Value::as_object);
            let Some(pos_idx) = attrs
                .and_then(|a| a.get("POSITION"))
                .and_then(Value::as_u64)
                .map(|v| v as usize)
            else {
                continue;
            };
            let Some((pos_bytes, count, pos_stride, 5126)) = accessor_slice(doc, bin, pos_idx)
            else {
                continue;
            };

            let norm_info = attrs
                .and_then(|a| a.get("NORMAL"))
                .and_then(Value::as_u64)
                .and_then(|i| accessor_slice(doc, bin, i as usize));
            let uv_info = attrs
                .and_then(|a| a.get("TEXCOORD_0"))
                .and_then(Value::as_u64)
                .and_then(|i| accessor_slice(doc, bin, i as usize));

            let mut verts = Vec::with_capacity(count);
            for i in 0..count {
                let po = i * pos_stride;
                let gx = read_f32_le(pos_bytes, po).unwrap_or(0.0);
                let gy = read_f32_le(pos_bytes, po + 4).unwrap_or(0.0);
                let gz = read_f32_le(pos_bytes, po + 8).unwrap_or(0.0);
                let zp = gltf_to_zup([gx, gy, gz]);
                let vp = Vec3::from_array(zp);
                min_v = min_v.min(vp);
                max_v = max_v.max(vp);

                let zn = if let Some((nb, n_cnt, ns, 5126)) = norm_info {
                    if i < n_cnt {
                        let no = i * ns;
                        gltf_to_zup([
                            read_f32_le(nb, no).unwrap_or(0.0),
                            read_f32_le(nb, no + 4).unwrap_or(1.0),
                            read_f32_le(nb, no + 8).unwrap_or(0.0),
                        ])
                    } else {
                        [0.0, 0.0, 1.0]
                    }
                } else {
                    [0.0, 0.0, 1.0]
                };

                let uv = if let Some((ub, u_cnt, us, 5126)) = uv_info {
                    if i < u_cnt {
                        let uo = i * us;
                        [
                            read_f32_le(ub, uo).unwrap_or(0.0),
                            read_f32_le(ub, uo + 4).unwrap_or(0.0),
                        ]
                    } else {
                        [zp[0], zp[1]]
                    }
                } else {
                    [zp[0], zp[1]]
                };

                verts.push(Vertex {
                    pos: zp,
                    normal: zn,
                    uv,
                });
            }

            let indices: Vec<u32> = if let Some(idx_acc) = prim
                .get("indices")
                .and_then(Value::as_u64)
                .map(|v| v as usize)
            {
                if let Some((ib, icnt, istride, comp)) = accessor_slice(doc, bin, idx_acc) {
                    let mut out_idx = Vec::with_capacity(icnt);
                    for k in 0..icnt {
                        let off = k * istride;
                        let val = match comp {
                            5125 => read_u32_le(ib, off).unwrap_or(0),
                            5123 => ib
                                .get(off..off + 2)
                                .and_then(|s| s.try_into().ok())
                                .map_or(0, |arr: [u8; 2]| u16::from_le_bytes(arr) as u32),
                            5121 => ib.get(off).copied().unwrap_or(0) as u32,
                            _ => 0,
                        };
                        out_idx.push(val);
                    }
                    out_idx
                } else {
                    (0..count as u32).collect()
                }
            } else {
                (0..count as u32).collect()
            };

            let material = extract_gltf_material(mats, prim);
            primitives.push(LoadedGlbPrimitive {
                material,
                vertices: verts,
                indices,
            });
        }
    }

    if primitives.is_empty() {
        return Err("GLB contained no valid mesh primitives".to_string());
    }

    Ok(normalize_asset_primitives(primitives))
}

fn extract_gltf_material(mats: Option<&Vec<Value>>, prim: &Value) -> MaterialDef {
    let mat_json = prim
        .get("material")
        .and_then(Value::as_u64)
        .and_then(|i| mats.and_then(|m| m.get(i as usize)));
    let Some(mj) = mat_json else {
        return MaterialDef {
            name: "AssetDefault".to_string(),
            roughness: 0.6,
            ..MaterialDef::default()
        };
    };
    let name = mj
        .get("name")
        .and_then(Value::as_str)
        .unwrap_or("AssetMat")
        .to_string();
    let pbr = mj.get("pbrMetallicRoughness");
    let mut base_color = [0.85f32, 0.85, 0.85, 1.0];
    if let Some(arr) = pbr
        .and_then(|p| p.get("baseColorFactor"))
        .and_then(Value::as_array)
    {
        for (i, v) in arr.iter().take(4).enumerate() {
            if let Some(f) = v.as_f64() {
                // glTF stores linear-light RGB; MaterialDef colors are display-referred sRGB.
                base_color[i] = if i < 3 {
                    linear_to_srgb(f as f32)
                } else {
                    f as f32
                };
            }
        }
    }
    let roughness = pbr
        .and_then(|p| p.get("roughnessFactor"))
        .and_then(Value::as_f64)
        .unwrap_or(0.6) as f32;
    let metallic = pbr
        .and_then(|p| p.get("metallicFactor"))
        .and_then(Value::as_f64)
        .unwrap_or(0.0) as f32;
    let transparent =
        mj.get("alphaMode").and_then(Value::as_str) == Some("BLEND") || base_color[3] < 0.99;

    let extras = mj.get("extras");
    let explicit_style = extras
        .and_then(|e| e.get("estisketch_style"))
        .and_then(Value::as_str)
        .and_then(MaterialStyle::from_str_lossy);
    let style = explicit_style
        .unwrap_or_else(|| infer_style_from_slot_name(&name, metallic, roughness, transparent));
    let pattern_scale = extras
        .and_then(|e| e.get("estisketch_pattern_scale"))
        .and_then(Value::as_f64)
        .map_or(1.0, |v| (v as f32).clamp(0.05, 25.0));
    let pattern_rotation_deg = extras
        .and_then(|e| e.get("estisketch_pattern_rotation_deg"))
        .and_then(Value::as_f64)
        .map_or(0.0, |v| v as f32);
    let albedo_texture = extras
        .and_then(|e| e.get("estisketch_albedo_texture"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(ToString::to_string);
    let normal_texture = extras
        .and_then(|e| e.get("estisketch_normal_texture"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(ToString::to_string);
    let roughness_texture = extras
        .and_then(|e| e.get("estisketch_roughness_texture"))
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(ToString::to_string);

    let extensions = mj.get("extensions");
    let emissive_strength = extensions
        .and_then(|ext| ext.get("KHR_materials_emissive_strength"))
        .and_then(|e| e.get("emissiveStrength"))
        .and_then(Value::as_f64)
        .map_or(1.0f32, |v| (v as f32).max(0.0));
    let mut emission = [0.0f32; 3];
    if let Some(arr) = mj.get("emissiveFactor").and_then(Value::as_array) {
        for (i, v) in arr.iter().take(3).enumerate() {
            if let Some(f) = v.as_f64() {
                emission[i] = (f as f32).clamp(0.0, 1.0) * emissive_strength;
            }
        }
    }
    if let Some(arr) = extras
        .and_then(|e| e.get("estisketch_emission"))
        .and_then(Value::as_array)
    {
        for (i, v) in arr.iter().take(3).enumerate() {
            if let Some(f) = v.as_f64() {
                emission[i] = (f as f32).max(0.0);
            }
        }
    }
    if emission.iter().all(|&c| c <= 1e-6) && name.eq_ignore_ascii_case("LightDiffuser") {
        emission = crate::materials::light_diffuser_material().emission;
    }

    let transmission = extensions
        .and_then(|ext| ext.get("KHR_materials_transmission"))
        .and_then(|t| t.get("transmissionFactor"))
        .and_then(Value::as_f64)
        .map(|v| (v as f32).clamp(0.0, 1.0))
        .unwrap_or_else(|| {
            if style == MaterialStyle::Glass {
                (1.0 - base_color[3]).clamp(0.5, 0.95)
            } else {
                0.0
            }
        });
    let ior = extensions
        .and_then(|ext| ext.get("KHR_materials_ior"))
        .and_then(|x| x.get("ior"))
        .and_then(Value::as_f64)
        .map_or(1.5f32, |v| (v as f32).clamp(1.0, 4.0));

    MaterialDef {
        name,
        base_color,
        roughness,
        metallic,
        style,
        pattern_scale,
        pattern_rotation_deg,
        transparent,
        albedo_texture,
        normal_texture,
        roughness_texture,
        emission,
        transmission,
        ior,
        ..MaterialDef::default()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::SceneState;
    use crate::glb_export::export_scene_mesh_to_glb;
    use crate::mesher::build_scene_mesh;
    use crate::scene_ir::{FixtureIR, SceneIR, SunIR, SCENE_IR_SCHEMA_VERSION};

    #[test]
    fn glb_round_trip_loads_primitives() {
        let mut state = SceneState::new();
        let fx = FixtureIR {
            id: "fx_toilet".into(),
            level_id: "lvl_0".into(),
            symbol_type: "toilet".into(),
            category: "bathroom_fixture".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.46,
            depth_m: 0.71,
            height_m: 0.74,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.038,
            countertop_material: "quartz".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };
        state
            .load_scene(SceneIR {
                schema_version: SCENE_IR_SCHEMA_VERSION,
                plan_center_in: [0.0, 0.0],
                sun: SunIR::default(),
                levels: vec![],
                walls: vec![],
                openings: vec![],
                rooms: vec![],
                roofs: vec![],
                footers: vec![],
                rim_bands: vec![],
                stairs: vec![],
                fixtures: vec![fx],
                columns: vec![],
                beams: vec![],
                railings: vec![],
                custom_assets: vec![],
                framing_members: vec![],
            })
            .unwrap();
        let built = build_scene_mesh(&state);
        let bytes = export_scene_mesh_to_glb(&built, &SunIR::default()).unwrap();
        let loaded = parse_glb_bytes(&bytes).expect("parse glb");
        assert!(!loaded.primitives.is_empty());
        assert!(loaded.size_m[0] > 0.2 && loaded.size_m[2] > 0.4);
    }

    #[test]
    fn missing_manifest_dir_returns_empty_library_without_panic() {
        let mut lib = AssetLibrary::load_from_dir(Path::new("/nonexistent/assets_dir")).unwrap();
        assert_eq!(lib.manifest_len(), 0);
        let fx = FixtureIR {
            id: "f1".into(),
            level_id: "l1".into(),
            symbol_type: "sofa".into(),
            category: "living".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 2.0,
            depth_m: 0.9,
            height_m: 0.85,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.0,
            countertop_material: "".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };
        assert!(lib.instantiate_fixture_parts(&fx).is_none());
    }

    #[test]
    fn obj_import_silhouette_hash_and_glb_conversion() {
        let obj = b"v 0 0 0\nv 2 0 0\nv 2 1 1\nv 0 1 1\nf 1 2 3 4\n";
        let asset = load_obj_bytes(obj).expect("parse obj");
        assert_eq!(asset.primitives.len(), 1);
        assert!((asset.size_m[0] - 2.0).abs() < 1e-4);
        assert!((asset.size_m[1] - 1.0).abs() < 1e-4);
        assert!((asset.size_m[2] - 1.0).abs() < 1e-4);

        let info = inspect_loaded_asset(&asset);
        assert_eq!(info.triangle_count, 2);
        assert!(info.silhouette_2d_m.len() >= 3);
        assert_eq!(info.mesh_hash.len(), 16);
        assert_eq!(info.mesh_hash, inspect_loaded_asset(&asset).mesh_hash);

        let glb = export_loaded_asset_to_glb(&asset, "pergola").expect("export obj->glb");
        let reparsed = parse_glb_bytes(&glb).expect("reparse glb");
        assert_eq!(info.mesh_hash, compute_asset_mesh_hash(&reparsed));
    }

    #[test]
    fn range_stove_cooktop_matches_base_cabinet_countertop_height() {
        let assets_dir = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("..")
            .join("..")
            .join("..")
            .join("src")
            .join("EstiSketch")
            .join("assets_3d");
        let mut lib = AssetLibrary::load_from_dir(&assets_dir).expect("load assets_3d manifest");

        let range_fx = FixtureIR {
            id: "fx_range".into(),
            level_id: "lvl_1".into(),
            symbol_type: "range_stove".into(),
            category: "kitchen_appliance".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.762,
            depth_m: 0.6604,
            height_m: 0.9144,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.0381,
            countertop_material: "quartz".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };
        let cab_fx = FixtureIR {
            id: "fx_cab".into(),
            level_id: "lvl_1".into(),
            symbol_type: "base_cabinet".into(),
            category: "kitchen_cabinet".into(),
            loc_m: [1.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.6096,
            depth_m: 0.6096,
            height_m: 0.9144,
            has_countertop: true,
            countertop_overhang_m: 0.0381,
            countertop_thickness_m: 0.0381,
            countertop_material: "quartz".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };

        let mut state = SceneState::new();
        state
            .load_scene(SceneIR {
                schema_version: SCENE_IR_SCHEMA_VERSION,
                plan_center_in: [0.0, 0.0],
                sun: SunIR::default(),
                levels: vec![],
                walls: vec![],
                openings: vec![],
                rooms: vec![],
                roofs: vec![],
                footers: vec![],
                rim_bands: vec![],
                stairs: vec![],
                fixtures: vec![range_fx, cab_fx],
                columns: vec![],
                beams: vec![],
                railings: vec![],
                custom_assets: vec![],
                framing_members: vec![],
            })
            .unwrap();
        let built = crate::mesher::build_scene_mesh_with_assets(&state, Some(&mut lib));

        let ct_part = built
            .parts
            .iter()
            .find(|p| p.sub_part == "RunCountertop")
            .expect("expected RunCountertop part");
        let ct_top_z = ct_part
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!(
            (ct_top_z - 0.9144).abs() < 1e-3,
            "countertop top expected at 0.9144 m, got {ct_top_z}"
        );

        let glass_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "fx_range" && p.material.name.contains("DarkGlass"))
            .expect("expected range_stove DarkGlass part");
        let cooktop_top_z = glass_part
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!(
            (0.9144..=0.935).contains(&cooktop_top_z),
            "range cooktop expected near 0.9144..0.935 m, got {cooktop_top_z}"
        );

        let body_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "fx_range" && p.material.name.contains("StainlessSteel"))
            .expect("expected range_stove StainlessSteel body part");
        let body_top_z = body_part
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!(
            body_top_z > 1.05,
            "range rear control panel expected > 1.05 m above floor, got {body_top_z}"
        );
    }

    #[test]
    fn manifest_v2_envelope_and_add_asset_root_merges_cleanly() {
        let tmp = std::env::temp_dir().join("estisketch_test_manifest_v2");
        let _ = std::fs::remove_dir_all(&tmp);
        let sub = tmp.join("user_sub");
        std::fs::create_dir_all(&sub).unwrap();

        let obj_bytes = b"v -0.5 0 0\nv 0.5 0 0\nv 0.5 1 0\nv -0.5 1 0\nv -0.5 0 -0.5\nv 0.5 0 -0.5\nf 1 2 3 4\nf 5 6 2 1\n";
        let asset = load_obj_bytes(obj_bytes).unwrap();
        let glb_bytes = export_loaded_asset_to_glb(&asset, "custom_bench").unwrap();
        let glb_file = sub.join("custom_bench.glb");
        std::fs::write(&glb_file, glb_bytes).unwrap();

        let v2_root = serde_json::json!({
            "schema_version": 2,
            "assets": {
                "floating_vanity": {
                    "generator": "parametric_rust",
                    "glb": null,
                    "license": "CC0-1.0",
                    "source": "rust",
                    "native_size_m": [0.9144, 0.5334, 0.8128],
                    "anchor": "bottom_center",
                    "recolor_slots": ["Body"]
                }
            }
        });
        std::fs::write(
            tmp.join("manifest.json"),
            serde_json::to_string_pretty(&v2_root).unwrap(),
        )
        .unwrap();

        let v2_user = serde_json::json!({
            "schema_version": 2,
            "assets": {
                "user_bench": {
                    "generator": "glb",
                    "glb": "custom_bench.glb",
                    "license": "CC0-1.0",
                    "source": "user",
                    "native_size_m": [1.0, 0.5, 1.0],
                    "anchor": "bottom_center",
                    "recolor_slots": ["ImportedObj"]
                }
            }
        });
        std::fs::write(
            sub.join("manifest.json"),
            serde_json::to_string_pretty(&v2_user).unwrap(),
        )
        .unwrap();

        let mut lib = AssetLibrary::load_from_dir(&tmp).unwrap();
        assert_eq!(lib.manifest_len(), 1);
        // parametric_rust entry returns None so mesher routes it to Rust procedural builders
        let mut fx = FixtureIR {
            id: "fv_1".into(),
            level_id: "lvl_0".into(),
            symbol_type: "floating_vanity".into(),
            category: "bathroom_vanity".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.9144,
            depth_m: 0.5334,
            height_m: 0.8128,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.038,
            countertop_material: "quartz".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };
        assert!(lib.instantiate_fixture_parts(&fx).is_none());

        let added = lib.add_asset_root(&tmp).unwrap();
        assert!(added >= 1);
        // add_asset_root on parent scans subdirs (`user_sub/manifest.json`) too
        let (seen_first, changed_first) = lib.add_asset_root_with_change_flag(&sub).unwrap();
        assert_eq!(seen_first, 1);
        assert!(changed_first);
        fx.symbol_type = "user_bench".into();
        let parts = lib
            .instantiate_fixture_parts(&fx)
            .expect("loaded user_bench");
        assert_eq!(parts.len(), 1);
        assert_eq!(parts[0].sub_part, "ImportedObj");

        // Repeat registration with identical manifest preserves cached GLB and reports unchanged.
        let (seen_repeat, changed_repeat) = lib.add_asset_root_with_change_flag(&sub).unwrap();
        assert_eq!(seen_repeat, 1);
        assert!(!changed_repeat);
        assert!(lib.cache.contains_key("user_bench"));

        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    fn obj_with_mtl_preserves_multi_slots_and_material_overrides() {
        let tmp = std::env::temp_dir().join("estisketch_test_obj_mtl");
        let _ = std::fs::remove_dir_all(&tmp);
        std::fs::create_dir_all(&tmp).unwrap();

        let mtl = "\
newmtl PrimaryWood
Kd 0.60 0.40 0.25
Pr 0.45
newmtl Cushion
Kd 0.20 0.35 0.55
Pr 0.88
map_Kd fabric_albedo.png
";
        std::fs::write(tmp.join("chair.mtl"), mtl).unwrap();
        std::fs::write(tmp.join("fabric_albedo.png"), b"placeholder").unwrap();

        let obj = "\
mtllib chair.mtl
v -0.3 0 -0.3
v 0.3 0 -0.3
v 0.3 0 0.3
v -0.3 0 0.3
v -0.25 0.45 -0.25
v 0.25 0.45 -0.25
v 0.25 0.45 0.25
v -0.25 0.45 0.25
usemtl PrimaryWood
f 1 2 3 4
usemtl Cushion
f 5 6 7 8
";
        let obj_path = tmp.join("chair.obj");
        std::fs::write(&obj_path, obj).unwrap();

        let opts = AssetImportOptions {
            unit_scale: Some(2.0),
            z_up_input: false,
            rotate_z_deg: 90.0,
            target_size_m: None,
            ..AssetImportOptions::default()
        };
        let glb_out = tmp.join("chair.glb");
        let info = convert_3d_asset_to_glb_with_options(&obj_path, &glb_out, &opts).unwrap();
        assert_eq!(info.material_slots.len(), 2);
        assert_eq!(info.material_slots[0].name, "PrimaryWood");
        assert_eq!(info.material_slots[0].style, "wood_fine");
        assert_eq!(info.material_slots[1].name, "Cushion");
        assert_eq!(info.material_slots[1].style, "fabric_woven");
        assert!(info.material_slots[1].albedo_texture.is_some());
        assert!(!info.symbol_2d_outer.is_empty());
        for pt in &info.symbol_2d_outer {
            assert!((-0.501..=0.501).contains(&pt[0]) && (-0.501..=0.501).contains(&pt[1]));
        }

        // Verify FixtureIR.material_overrides applies cleanly per-slot when instantiated
        let mut overrides = HashMap::new();
        overrides.insert(
            "Cushion".to_string(),
            crate::scene_ir::MaterialOverrideIR {
                color: Some([0.85, 0.25, 0.20]),
                roughness: Some(0.32),
                metallic: Some(0.05),
                style: Some("leather".to_string()),
                pattern_scale: Some(1.5),
                texture_id: Some("custom_tex_1".to_string()),
            },
        );
        let fx = FixtureIR {
            id: "fx_chair".into(),
            level_id: "lvl_0".into(),
            symbol_type: "custom".into(),
            category: "dining_furniture".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 1.2,
            depth_m: 1.2,
            height_m: 0.9,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.0,
            countertop_material: "quartz".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: overrides,
            custom_glb_path: Some(glb_out.to_string_lossy().into_owned()),
            shower_specs: None,
        };
        let mut lib = AssetLibrary::default();
        let parts = lib
            .instantiate_fixture_parts(&fx)
            .expect("custom glb parts");
        let cushion = parts.iter().find(|p| p.sub_part == "Cushion").unwrap();
        assert!((cushion.material.base_color[0] - 0.85).abs() < 1e-4);
        assert_eq!(cushion.material.style, MaterialStyle::Leather);
        assert_eq!(
            cushion.material.albedo_texture.as_deref(),
            Some("custom_tex_1")
        );

        let _ = std::fs::remove_dir_all(&tmp);
    }

    #[test]
    fn bundled_lighting_glb_light_diffuser_defaults_to_emissive() {
        let root =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../src/EstiSketch/assets_3d");
        let fx = FixtureIR {
            id: "fx_pendant".into(),
            level_id: "lvl_0".into(),
            symbol_type: "pendant_light".into(),
            category: "lighting_ventilation".into(),
            loc_m: [0.0, 0.0, 2.2],
            rot_z_rad: 0.0,
            width_m: 0.4,
            depth_m: 0.4,
            height_m: 0.5,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.0,
            countertop_material: "quartz".into(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };
        if let Ok(mut lib) = AssetLibrary::load_from_dir(&root) {
            if let Some(parts) = lib.instantiate_fixture_parts(&fx) {
                let diffuser = parts
                    .iter()
                    .find(|p| p.material.name.eq_ignore_ascii_case("LightDiffuser"))
                    .expect("LightDiffuser slot on pendant_light.glb");
                assert!(diffuser.material.is_emissive());
            }
        }
    }

    #[test]
    fn import_options_rotate_xy_simplify_crease_detail_and_slot_remap() {
        // Build a subdivided 16x16 flat grid (512 triangles) tilted into a box-like height
        let grid_n = 16usize;
        let mut vertices = Vec::new();
        for iy in 0..=grid_n {
            for ix in 0..=grid_n {
                let x = (ix as f32 / grid_n as f32) - 0.5;
                let y = (iy as f32 / grid_n as f32) * 0.5 - 0.25;
                let z = (ix as f32 / grid_n as f32).sin() * 2.0;
                vertices.push(Vertex {
                    pos: [x, y, z],
                    normal: [0.0, 0.0, 1.0],
                    uv: [ix as f32 / grid_n as f32, iy as f32 / grid_n as f32],
                });
            }
        }
        let mut indices = Vec::new();
        let stride = (grid_n + 1) as u32;
        for iy in 0..grid_n {
            for ix in 0..grid_n {
                let a = iy as u32 * stride + ix as u32;
                let b = a + 1;
                let c = a + stride;
                let d = c + 1;
                indices.extend_from_slice(&[a, b, d, a, d, c]);
            }
        }
        let mut asset = normalize_asset_primitives(vec![LoadedGlbPrimitive {
            material: MaterialDef {
                name: "OldMat".into(),
                ..MaterialDef::default()
            },
            vertices,
            indices,
        }]);
        let orig_tris = asset.primitives[0].indices.len() / 3;
        assert_eq!(orig_tris, 512);
        let orig_size = asset.size_m;

        // Check crease_detail while top-facing wave normals point toward +Z
        let ins_no_crease = inspect_loaded_asset_with_detail(&asset, 0.0);
        assert!(ins_no_crease.symbol_2d_creases.is_empty());
        let ins_detail = inspect_loaded_asset_with_detail(&asset, 1.0);
        assert!(!ins_detail.symbol_2d_creases.is_empty());

        let mut slot_map = HashMap::new();
        slot_map.insert("oldmat".into(), "PrimaryWood".into());
        let opts = AssetImportOptions {
            rotate_x_deg: 90.0,
            rotate_y_deg: 0.0,
            rotate_z_deg: 0.0,
            max_triangles: Some(180),
            crease_detail: 0.0,
            material_slot_map: slot_map,
            ..AssetImportOptions::default()
        };
        apply_import_options(&mut asset, &opts);
        // Rotating 90° around X swaps depth (Y) and height (Z)
        assert!((asset.size_m[1] - orig_size[2]).abs() < 0.08);
        assert!((asset.size_m[2] - orig_size[1]).abs() < 0.08);
        let new_tris = asset.primitives[0].indices.len() / 3;
        assert!(new_tris < orig_tris);
        assert!(new_tris <= 180);
        assert_eq!(asset.primitives[0].material.name, "PrimaryWood");
        assert_eq!(asset.primitives[0].material.style, MaterialStyle::WoodFine);
    }

    #[test]
    fn resolve_safe_relative_path_rejects_traversal_and_absolute_paths() {
        let root = std::env::temp_dir().join("estisketch_sec_root_test");
        let _ = std::fs::remove_dir_all(&root);
        std::fs::create_dir_all(&root).unwrap();
        let valid_file = root.join("mesh.glb");
        std::fs::write(&valid_file, b"glTF").unwrap();

        assert!(resolve_safe_relative_path(&root, "mesh.glb").is_ok());
        assert!(resolve_safe_relative_path(&root, "../etc/passwd").is_err());
        assert!(resolve_safe_relative_path(&root, "/etc/passwd").is_err());
        assert!(resolve_safe_relative_path(&root, "").is_err());
        assert!(read_bounded_bytes(&valid_file, 2).is_err());
        assert!(read_bounded_bytes(&valid_file, 16).is_ok());

        let _ = std::fs::remove_dir_all(&root);
    }
}
