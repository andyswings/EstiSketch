//! Spec-compliant glTF 2.0 binary (`.glb`) exporter for compiled EstiSketch meshes.
//!
//! Converts EstiSketch **Z-up** meters `(x, y, z)` to glTF **Y-up** meters
//! `(x, z, -y)` on vertices and normals, preserving right-handed triangle winding.

use std::collections::{BTreeSet, HashMap};
use std::fs::File;
use std::io::Write;
use std::path::Path;

use serde_json::{json, Map, Value};

use crate::assets::LoadedGlbAsset;
use crate::mesh::{
    extract_point_lights, srgb_to_linear, BuiltSceneMesh, MaterialDef, MaterialKey, MeshPart,
};
use crate::scene_ir::SunIR;

/// Pre-encoded raster image payload (PNG or JPEG) ready for glTF 2.0 buffer embedding.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EncodedImage {
    /// glTF MIME type (`"image/png"` or `"image/jpeg"`).
    pub mime_type: String,
    /// Raw encoded file bytes.
    pub bytes: Vec<u8>,
}

const GLB_MAGIC: u32 = 0x4654_6C67; // "glTF"
const GLB_VERSION: u32 = 2;
const CHUNK_JSON: u32 = 0x4E4F_534A; // "JSON"
const CHUNK_BIN: u32 = 0x004E_4942; // "BIN\0"

fn to_gltf_vec3(v: [f32; 3]) -> [f32; 3] {
    [v[0], v[2], -v[1]]
}

struct ImagePacker<'a> {
    textures_src: Option<&'a HashMap<String, EncodedImage>>,
    bin: &'a mut Vec<u8>,
    buffer_views: &'a mut Vec<Value>,
    images_json: Vec<Value>,
    textures_json: Vec<Value>,
    samplers_json: Vec<Value>,
    tex_map: HashMap<String, usize>,
    extensions_used: &'a mut BTreeSet<&'static str>,
}

impl<'a> ImagePacker<'a> {
    fn embed_texture_info(&mut self, tex_id: &str, mat: &MaterialDef) -> Option<Value> {
        let img = self.textures_src?.get(tex_id)?;
        if img.bytes.is_empty() {
            return None;
        }
        let tex_idx = if let Some(&existing) = self.tex_map.get(tex_id) {
            existing
        } else {
            if self.samplers_json.is_empty() {
                self.samplers_json.push(json!({
                    "magFilter": 9729,
                    "minFilter": 9987,
                    "wrapS": 10497,
                    "wrapT": 10497
                }));
            }
            while !self.bin.len().is_multiple_of(4) {
                self.bin.push(0);
            }
            let offset = self.bin.len();
            self.bin.extend_from_slice(&img.bytes);
            let len = img.bytes.len();
            while !self.bin.len().is_multiple_of(4) {
                self.bin.push(0);
            }
            let bv_idx = self.buffer_views.len();
            self.buffer_views.push(json!({
                "buffer": 0,
                "byteOffset": offset,
                "byteLength": len
            }));
            let img_idx = self.images_json.len();
            self.images_json.push(json!({
                "bufferView": bv_idx,
                "mimeType": img.mime_type,
                "name": tex_id
            }));
            let idx = self.textures_json.len();
            self.textures_json.push(json!({
                "sampler": 0,
                "source": img_idx
            }));
            self.tex_map.insert(tex_id.to_string(), idx);
            idx
        };

        let mut info = json!({ "index": tex_idx });
        if (mat.pattern_scale - 1.0).abs() > 1e-4 || mat.pattern_rotation_deg.abs() > 1e-4 {
            let inv = 1.0 / mat.pattern_scale.max(0.1);
            info["extensions"] = json!({
                "KHR_texture_transform": {
                    "scale": [inv, inv],
                    "rotation": mat.pattern_rotation_deg.to_radians()
                }
            });
            self.extensions_used.insert("KHR_texture_transform");
        }
        Some(info)
    }
}

/// Build the glTF material JSON for `mat`, embedding any referenced textures via `packer`.
///
/// `baseColorFactor` is converted from EstiSketch's display-referred sRGB to the linear light
/// glTF requires (otherwise Blender renders every surface washed out). The procedural pattern
/// family, pattern scale/rotation (**degrees**), and original sRGB color travel in `extras` so
/// importers can rebuild procedural shaders; UVs (`TEXCOORD_0`) are in **meters**.
fn material_to_gltf(mat: &MaterialDef, packer: &mut ImagePacker<'_>) -> Value {
    let [r, g, b, a] = mat.base_color;
    let linear = [srgb_to_linear(r), srgb_to_linear(g), srgb_to_linear(b), a];
    let mut extras = json!({
        "estisketch_style": mat.style.as_str(),
        "estisketch_pattern_scale": mat.pattern_scale,
        "estisketch_pattern_rotation_deg": mat.pattern_rotation_deg,
        "estisketch_base_color_srgb": [r, g, b, a],
        "estisketch_albedo_texture_is_tinted": mat.albedo_texture_is_tinted
    });
    if let Some(ref tex) = mat.albedo_texture {
        extras["estisketch_albedo_texture"] = json!(tex);
    }
    if let Some(ref tex) = mat.normal_texture {
        extras["estisketch_normal_texture"] = json!(tex);
    }
    if let Some(ref tex) = mat.roughness_texture {
        extras["estisketch_roughness_texture"] = json!(tex);
    }

    let mut pbr = json!({
        "baseColorFactor": linear,
        "metallicFactor": mat.metallic,
        "roughnessFactor": mat.roughness
    });
    if let Some(ref tex_id) = mat.albedo_texture {
        if let Some(info) = packer.embed_texture_info(tex_id, mat) {
            pbr["baseColorTexture"] = info;
            if !mat.albedo_texture_is_tinted {
                pbr["baseColorFactor"] = json!([1.0, 1.0, 1.0, a]);
            }
        }
    }
    if let Some(ref tex_id) = mat.roughness_texture {
        if let Some(info) = packer.embed_texture_info(tex_id, mat) {
            pbr["metallicRoughnessTexture"] = info;
            pbr["roughnessFactor"] = json!(1.0);
        }
    }

    let mut m = json!({
        "name": mat.name,
        "pbrMetallicRoughness": pbr,
        "doubleSided": mat.transparent,
        "extras": extras
    });

    if let Some(ref tex_id) = mat.normal_texture {
        if let Some(info) = packer.embed_texture_info(tex_id, mat) {
            m["normalTexture"] = info;
        }
    }

    let mut mat_exts: Map<String, Value> = Map::new();
    let peak = mat.emission[0].max(mat.emission[1]).max(mat.emission[2]);
    if peak > 1e-6 {
        m["emissiveFactor"] = json!([
            mat.emission[0] / peak,
            mat.emission[1] / peak,
            mat.emission[2] / peak
        ]);
        if peak > 1.0 {
            mat_exts.insert(
                "KHR_materials_emissive_strength".to_string(),
                json!({ "emissiveStrength": peak }),
            );
            packer
                .extensions_used
                .insert("KHR_materials_emissive_strength");
        }
    }

    if mat.transmission > 1e-4 {
        mat_exts.insert(
            "KHR_materials_transmission".to_string(),
            json!({ "transmissionFactor": mat.transmission.clamp(0.0, 1.0) }),
        );
        packer.extensions_used.insert("KHR_materials_transmission");
    }
    if (mat.ior - 1.5).abs() > 1e-4 || mat.transmission > 1e-4 {
        mat_exts.insert(
            "KHR_materials_ior".to_string(),
            json!({ "ior": mat.ior.max(1.0) }),
        );
        packer.extensions_used.insert("KHR_materials_ior");
    }

    if !mat_exts.is_empty() {
        m["extensions"] = Value::Object(mat_exts);
    }
    if mat.transparent {
        m["alphaMode"] = json!("BLEND");
    }
    m
}

/// Export a compiled [`BuiltSceneMesh`] and sun metadata into a glTF 2.0 `.glb` byte buffer.
pub fn export_scene_mesh_to_glb(mesh: &BuiltSceneMesh, sun: &SunIR) -> Result<Vec<u8>, String> {
    export_scene_mesh_to_glb_with_textures(mesh, sun, None)
}

/// Export a compiled [`BuiltSceneMesh`], sun metadata, and optional encoded images into a `.glb`.
pub fn export_scene_mesh_to_glb_with_textures(
    mesh: &BuiltSceneMesh,
    sun: &SunIR,
    textures: Option<&HashMap<String, EncodedImage>>,
) -> Result<Vec<u8>, String> {
    let mut bin: Vec<u8> = Vec::new();
    let mut buffer_views: Vec<Value> = Vec::new();
    let mut accessors: Vec<Value> = Vec::new();
    let mut materials_json: Vec<Value> = Vec::new();
    let mut mat_map: HashMap<MaterialKey, usize> = HashMap::new();
    let mut meshes_json: Vec<Value> = Vec::new();
    let mut nodes_json: Vec<Value> = Vec::new();
    let mut root_children: Vec<usize> = Vec::new();
    let mut extensions_used: BTreeSet<&'static str> = BTreeSet::new();
    let mut packer = ImagePacker {
        textures_src: textures,
        bin: &mut bin,
        buffer_views: &mut buffer_views,
        images_json: Vec::new(),
        textures_json: Vec::new(),
        samplers_json: Vec::new(),
        tex_map: HashMap::new(),
        extensions_used: &mut extensions_used,
    };

    for part in &mesh.parts {
        if part.vertices.is_empty() || part.indices.is_empty() {
            continue;
        }

        let mat_key = part.material.quant_key();
        let mat_idx = if let Some(&idx) = mat_map.get(&mat_key) {
            idx
        } else {
            let idx = materials_json.len();
            mat_map.insert(mat_key, idx);
            materials_json.push(material_to_gltf(&part.material, &mut packer));
            idx
        };

        // Pack interleaved/separate tightly aligned attribute slices into BIN chunk
        let v_count = part.vertices.len();
        let pos_offset = packer.bin.len();
        let mut p_min = [f32::INFINITY; 3];
        let mut p_max = [f32::NEG_INFINITY; 3];
        for v in &part.vertices {
            let gp = to_gltf_vec3(v.pos);
            for axis in 0..3 {
                p_min[axis] = p_min[axis].min(gp[axis]);
                p_max[axis] = p_max[axis].max(gp[axis]);
                packer.bin.extend_from_slice(&gp[axis].to_le_bytes());
            }
        }
        let pos_len = packer.bin.len() - pos_offset;

        let norm_offset = packer.bin.len();
        for v in &part.vertices {
            let gn = to_gltf_vec3(v.normal);
            for val in gn {
                packer.bin.extend_from_slice(&val.to_le_bytes());
            }
        }
        let norm_len = packer.bin.len() - norm_offset;

        let uv_offset = packer.bin.len();
        for v in &part.vertices {
            packer.bin.extend_from_slice(&v.uv[0].to_le_bytes());
            packer.bin.extend_from_slice(&v.uv[1].to_le_bytes());
        }
        let uv_len = packer.bin.len() - uv_offset;

        let idx_offset = packer.bin.len();
        for &idx in &part.indices {
            packer.bin.extend_from_slice(&idx.to_le_bytes());
        }
        let idx_len = packer.bin.len() - idx_offset;

        let bv_pos = packer.buffer_views.len();
        packer.buffer_views.push(json!({
            "buffer": 0, "byteOffset": pos_offset, "byteLength": pos_len, "target": 34962
        }));
        let bv_norm = packer.buffer_views.len();
        packer.buffer_views.push(json!({
            "buffer": 0, "byteOffset": norm_offset, "byteLength": norm_len, "target": 34962
        }));
        let bv_uv = packer.buffer_views.len();
        packer.buffer_views.push(json!({
            "buffer": 0, "byteOffset": uv_offset, "byteLength": uv_len, "target": 34962
        }));
        let bv_idx = packer.buffer_views.len();
        packer.buffer_views.push(json!({
            "buffer": 0, "byteOffset": idx_offset, "byteLength": idx_len, "target": 34963
        }));

        let acc_pos = accessors.len();
        accessors.push(json!({
            "bufferView": bv_pos,
            "componentType": 5126, // FLOAT
            "count": v_count,
            "type": "VEC3",
            "min": p_min,
            "max": p_max
        }));
        let acc_norm = accessors.len();
        accessors.push(json!({
            "bufferView": bv_norm,
            "componentType": 5126,
            "count": v_count,
            "type": "VEC3"
        }));
        let acc_uv = accessors.len();
        accessors.push(json!({
            "bufferView": bv_uv,
            "componentType": 5126,
            "count": v_count,
            "type": "VEC2"
        }));
        let acc_idx = accessors.len();
        accessors.push(json!({
            "bufferView": bv_idx,
            "componentType": 5125, // UNSIGNED_INT
            "count": part.indices.len(),
            "type": "SCALAR"
        }));

        let mesh_idx = meshes_json.len();
        meshes_json.push(json!({
            "name": format!("{}:{}", part.entity_id, part.sub_part),
            "primitives": [{
                "attributes": {
                    "POSITION": acc_pos,
                    "NORMAL": acc_norm,
                    "TEXCOORD_0": acc_uv
                },
                "indices": acc_idx,
                "material": mat_idx
            }]
        }));

        let node_idx = nodes_json.len();
        nodes_json.push(json!({
            "name": format!("{}_{}", part.entity_id, part.sub_part),
            "mesh": mesh_idx,
            "extras": {
                "estisketch_id": part.entity_id,
                "entity_kind": part.entity_kind,
                "level_id": part.level_id,
                "sub_part": part.sub_part
            }
        }));
        root_children.push(node_idx);
    }

    let images_json = packer.images_json;
    let textures_json = packer.textures_json;
    let samplers_json = packer.samplers_json;

    let point_lights = extract_point_lights(mesh);
    let mut lights_json: Vec<Value> = Vec::new();
    if !point_lights.is_empty() {
        extensions_used.insert("KHR_lights_punctual");
        for (idx, pl) in point_lights.iter().enumerate() {
            let intensity_cd = (pl.gl_intensity * 55.0).clamp(60.0, 200.0);
            lights_json.push(json!({
                "name": format!("Light_{}", pl.entity_id),
                "type": "point",
                "color": pl.tint,
                "intensity": intensity_cd,
                "range": pl.range_m
            }));
            let node_idx = nodes_json.len();
            nodes_json.push(json!({
                "name": format!("EstiSketch_Light_{}", pl.entity_id),
                "translation": to_gltf_vec3(pl.pos),
                "extensions": {
                    "KHR_lights_punctual": { "light": idx }
                },
                "extras": {
                    "estisketch_id": pl.entity_id,
                    "entity_kind": "light",
                    "level_id": pl.level_id,
                    "estisketch_intensity_cd": intensity_cd
                }
            }));
            root_children.push(node_idx);
        }
    }

    while !bin.len().is_multiple_of(4) {
        bin.push(0);
    }

    let mut doc_map: Map<String, Value> = Map::new();
    doc_map.insert(
        "asset".to_string(),
        json!({
            "version": "2.0",
            "generator": "EstiSketch estisketch_3d_core",
            "extras": {
                "north_angle_deg": sun.north_angle_deg,
                "sun_azimuth_deg": sun.azimuth_deg,
                "sun_elevation_deg": sun.elevation_deg
            }
        }),
    );
    if !extensions_used.is_empty() {
        let exts_list: Vec<&str> = extensions_used.into_iter().collect();
        doc_map.insert("extensionsUsed".to_string(), json!(exts_list));
    }
    if !lights_json.is_empty() {
        doc_map.insert(
            "extensions".to_string(),
            json!({
                "KHR_lights_punctual": { "lights": lights_json }
            }),
        );
    }
    doc_map.insert("scene".to_string(), json!(0));
    doc_map.insert(
        "scenes".to_string(),
        json!([{
            "name": "EstiSketchScene",
            "nodes": root_children
        }]),
    );
    doc_map.insert("nodes".to_string(), Value::Array(nodes_json));
    doc_map.insert("meshes".to_string(), Value::Array(meshes_json));
    doc_map.insert("materials".to_string(), Value::Array(materials_json));
    if !images_json.is_empty() {
        doc_map.insert("images".to_string(), Value::Array(images_json));
        doc_map.insert("textures".to_string(), Value::Array(textures_json));
        doc_map.insert("samplers".to_string(), Value::Array(samplers_json));
    }
    doc_map.insert("accessors".to_string(), Value::Array(accessors));
    doc_map.insert("bufferViews".to_string(), Value::Array(buffer_views));
    doc_map.insert("buffers".to_string(), json!([{ "byteLength": bin.len() }]));
    let doc = Value::Object(doc_map);

    let mut json_bytes = serde_json::to_vec(&doc).map_err(|e| e.to_string())?;
    while !json_bytes.len().is_multiple_of(4) {
        json_bytes.push(b' ');
    }

    let total_len = 12 + 8 + json_bytes.len() + 8 + bin.len();
    let mut out = Vec::with_capacity(total_len);
    out.extend_from_slice(&GLB_MAGIC.to_le_bytes());
    out.extend_from_slice(&GLB_VERSION.to_le_bytes());
    out.extend_from_slice(&(total_len as u32).to_le_bytes());

    out.extend_from_slice(&(json_bytes.len() as u32).to_le_bytes());
    out.extend_from_slice(&CHUNK_JSON.to_le_bytes());
    out.extend_from_slice(&json_bytes);

    out.extend_from_slice(&(bin.len() as u32).to_le_bytes());
    out.extend_from_slice(&CHUNK_BIN.to_le_bytes());
    out.extend_from_slice(&bin);

    Ok(out)
}

/// Write a compiled scene mesh to `path` as a `.glb` binary and return bytes written.
pub fn write_glb_file(path: &Path, mesh: &BuiltSceneMesh, sun: &SunIR) -> Result<usize, String> {
    write_glb_file_with_textures(path, mesh, sun, None)
}

/// Write a compiled scene mesh and optional encoded textures to `path` as a `.glb` binary.
pub fn write_glb_file_with_textures(
    path: &Path,
    mesh: &BuiltSceneMesh,
    sun: &SunIR,
    textures: Option<&HashMap<String, EncodedImage>>,
) -> Result<usize, String> {
    let bytes = export_scene_mesh_to_glb_with_textures(mesh, sun, textures)?;
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
    }
    let mut file = File::create(path).map_err(|e| e.to_string())?;
    file.write_all(&bytes).map_err(|e| e.to_string())?;
    Ok(bytes.len())
}

/// Serialize a decoded [`LoadedGlbAsset`] into normalized binary glTF 2.0 (`.glb`) bytes.
pub fn export_loaded_asset_to_glb(asset: &LoadedGlbAsset, name: &str) -> Result<Vec<u8>, String> {
    let entity_name = if name.trim().is_empty() {
        "custom_asset"
    } else {
        name.trim()
    };
    let mut parts: Vec<MeshPart> = Vec::with_capacity(asset.primitives.len());
    for (idx, prim) in asset.primitives.iter().enumerate() {
        if prim.vertices.is_empty() || prim.indices.is_empty() {
            continue;
        }
        let mut z_min = f32::INFINITY;
        let mut z_max = f32::NEG_INFINITY;
        for v in &prim.vertices {
            z_min = z_min.min(v.pos[2]);
            z_max = z_max.max(v.pos[2]);
        }
        parts.push(MeshPart {
            entity_id: entity_name.to_string(),
            entity_kind: "custom_asset".to_string(),
            level_id: String::new(),
            sub_part: format!("Primitive_{idx}"),
            is_roof_or_ceiling: false,
            is_wall: false,
            z_min_m: z_min,
            z_max_m: z_max,
            material: prim.material.clone(),
            vertices: prim.vertices.clone(),
            indices: prim.indices.clone(),
        });
    }
    let mut built = BuiltSceneMesh {
        parts,
        ..BuiltSceneMesh::default()
    };
    built.recompute_bounds();
    export_scene_mesh_to_glb(&built, &SunIR::default())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::materials::wall_finish_material;
    use crate::mesh::{linear_to_srgb, MaterialStyle, MeshBuilder, PartFlags};
    use glam::Vec3;

    #[test]
    fn glb_header_and_json_chunk_valid() {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(Vec3::new(0.0, 0.0, 0.5), 0.0, Vec3::ZERO, Vec3::ONE);
        let part = mb
            .into_part(
                "wall_1",
                "wall",
                "lvl_0",
                "LeftFace",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: true,
                },
                wall_finish_material("Drywall", None),
            )
            .expect("box part");
        assert_ne!(part.material.style as u32, MaterialStyle::Glass as u32);
        let mut scene_mesh = BuiltSceneMesh {
            parts: vec![part],
            bounds_min: [0.0; 3],
            bounds_max: [0.0; 3],
            levels: vec![],
            portals: vec![],
        };
        scene_mesh.recompute_bounds();
        let bytes = export_scene_mesh_to_glb(&scene_mesh, &SunIR::default()).expect("glb");
        assert!(bytes.len() > 20);
        let magic = u32::from_le_bytes(bytes[0..4].try_into().unwrap());
        let version = u32::from_le_bytes(bytes[4..8].try_into().unwrap());
        let declared_len = u32::from_le_bytes(bytes[8..12].try_into().unwrap()) as usize;
        assert_eq!(magic, GLB_MAGIC);
        assert_eq!(version, 2);
        assert_eq!(declared_len, bytes.len());

        let json_len = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
        let json_slice = &bytes[20..20 + json_len];
        let v: serde_json::Value = serde_json::from_slice(json_slice).expect("valid json");
        assert_eq!(v["asset"]["version"], "2.0");
        assert_eq!(v["nodes"][0]["extras"]["estisketch_id"], "wall_1");
        assert!(v.get("extensionsUsed").is_none());
        assert!(v.get("images").is_none());
        assert!(v.get("textures").is_none());
        assert!(v.get("samplers").is_none());
    }

    #[test]
    fn material_export_linearizes_color_and_writes_style_extras() {
        let mat = wall_finish_material("Brick", Some([0.5, 0.25, 1.0]));
        let mut bin = Vec::new();
        let mut bvs = Vec::new();
        let mut exts = BTreeSet::new();
        let mut packer = ImagePacker {
            textures_src: None,
            bin: &mut bin,
            buffer_views: &mut bvs,
            images_json: Vec::new(),
            textures_json: Vec::new(),
            samplers_json: Vec::new(),
            tex_map: HashMap::new(),
            extensions_used: &mut exts,
        };
        let m = material_to_gltf(&mat, &mut packer);
        let factor = m["pbrMetallicRoughness"]["baseColorFactor"]
            .as_array()
            .expect("factor");
        let r = factor[0].as_f64().unwrap();
        let b = factor[2].as_f64().unwrap();
        // sRGB 0.5 is ~0.214 linear; 1.0 stays 1.0.
        assert!((r - 0.214).abs() < 0.002, "r = {r}");
        assert!((b - 1.0).abs() < 1e-6);
        assert_eq!(factor[3].as_f64().unwrap(), 1.0);
        assert_eq!(m["extras"]["estisketch_style"], "brick");
        let srgb = m["extras"]["estisketch_base_color_srgb"]
            .as_array()
            .expect("srgb");
        assert!((srgb[0].as_f64().unwrap() - 0.5).abs() < 1e-6);
    }

    #[test]
    fn srgb_linear_round_trip() {
        for i in 0..=20 {
            let c = i as f32 / 20.0;
            assert!((linear_to_srgb(srgb_to_linear(c)) - c).abs() < 1e-5);
        }
    }

    #[test]
    fn material_export_writes_emission_transmission_and_ior() {
        let mut bin = Vec::new();
        let mut bvs = Vec::new();
        let mut exts = BTreeSet::new();
        let mut packer = ImagePacker {
            textures_src: None,
            bin: &mut bin,
            buffer_views: &mut bvs,
            images_json: Vec::new(),
            textures_json: Vec::new(),
            samplers_json: Vec::new(),
            tex_map: HashMap::new(),
            extensions_used: &mut exts,
        };
        let diffuser = crate::materials::light_diffuser_material();
        let dm = material_to_gltf(&diffuser, &mut packer);
        let ef = dm["emissiveFactor"].as_array().expect("emissiveFactor");
        assert!((ef[0].as_f64().unwrap() - 1.0).abs() < 1e-5);
        let es = dm["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"]
            .as_f64()
            .unwrap();
        assert!(es > 10.0, "expected strong emission, got {es}");
        assert!(packer
            .extensions_used
            .contains("KHR_materials_emissive_strength"));

        let glass = crate::materials::glass_material();
        let gm = material_to_gltf(&glass, &mut packer);
        assert_eq!(gm["alphaMode"], "BLEND");
        let tf = gm["extensions"]["KHR_materials_transmission"]["transmissionFactor"]
            .as_f64()
            .unwrap();
        assert!((tf - 0.88).abs() < 1e-4);
        let ior = gm["extensions"]["KHR_materials_ior"]["ior"]
            .as_f64()
            .unwrap();
        assert!((ior - 1.5).abs() < 1e-4);
        assert!(packer
            .extensions_used
            .contains("KHR_materials_transmission"));
        assert!(packer.extensions_used.contains("KHR_materials_ior"));
    }

    #[test]
    fn glb_export_emits_punctual_point_lights_for_emissive_parts() {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(Vec3::new(1.0, 2.0, 2.4), 0.0, Vec3::ZERO, Vec3::splat(0.25));
        let part = mb
            .into_part(
                "fx_light_1",
                "fixture",
                "lvl_0",
                "Diffuser",
                PartFlags {
                    is_roof_or_ceiling: true,
                    is_wall: false,
                },
                crate::materials::light_diffuser_material(),
            )
            .expect("diffuser");
        let mut mesh = BuiltSceneMesh {
            parts: vec![part],
            bounds_min: [0.0; 3],
            bounds_max: [0.0; 3],
            levels: vec![],
            portals: vec![],
        };
        mesh.recompute_bounds();
        let bytes = export_scene_mesh_to_glb(&mesh, &SunIR::default()).expect("glb");
        let json_len = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
        let v: serde_json::Value = serde_json::from_slice(&bytes[20..20 + json_len]).expect("json");
        let exts = v["extensionsUsed"].as_array().expect("extensionsUsed");
        assert!(exts.iter().any(|e| e == "KHR_lights_punctual"));
        assert!(exts.iter().any(|e| e == "KHR_materials_emissive_strength"));
        let lights = v["extensions"]["KHR_lights_punctual"]["lights"]
            .as_array()
            .expect("lights");
        assert_eq!(lights.len(), 1);
        assert_eq!(lights[0]["type"], "point");
        assert!(lights[0]["intensity"].as_f64().unwrap() >= 60.0);
        let light_node = v["nodes"]
            .as_array()
            .unwrap()
            .iter()
            .find(|n| n["name"] == "EstiSketch_Light_fx_light_1")
            .expect("light node");
        assert_eq!(light_node["extensions"]["KHR_lights_punctual"]["light"], 0);
        assert_eq!(light_node["extras"]["entity_kind"], "light");
    }

    #[test]
    fn glb_export_embeds_referenced_textures_and_respects_tint() {
        let mut mb1 = MeshBuilder::new();
        mb1.push_oriented_box(Vec3::new(0.0, 0.0, 0.5), 0.0, Vec3::ZERO, Vec3::ONE);
        let mut mat_untinted = wall_finish_material("Brick", None);
        mat_untinted.pattern_rotation_deg = 15.0;
        let p1 = mb1
            .into_part(
                "w_untinted",
                "wall",
                "lvl_0",
                "RightFace",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: true,
                },
                mat_untinted,
            )
            .expect("p1");

        let mut mb2 = MeshBuilder::new();
        mb2.push_oriented_box(Vec3::new(2.0, 0.0, 0.5), 0.0, Vec3::ZERO, Vec3::ONE);
        let mat_tinted = wall_finish_material("Lap Siding", Some([0.2, 0.4, 0.6]));
        let p2 = mb2
            .into_part(
                "w_tinted",
                "wall",
                "lvl_0",
                "RightFace",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: true,
                },
                mat_tinted,
            )
            .expect("p2");

        let mut mesh = BuiltSceneMesh {
            parts: vec![p1, p2],
            bounds_min: [0.0; 3],
            bounds_max: [0.0; 3],
            levels: vec![],
            portals: vec![],
        };
        mesh.recompute_bounds();

        let fake_png = EncodedImage {
            mime_type: "image/png".to_string(),
            bytes: vec![0x89, b'P', b'N', b'G', 1, 2, 3],
        };
        let mut tex_map = HashMap::new();
        tex_map.insert("builtin/brick/albedo".to_string(), fake_png.clone());
        tex_map.insert("builtin/brick/roughness".to_string(), fake_png.clone());
        tex_map.insert("builtin/brick/normal".to_string(), fake_png.clone());
        tex_map.insert("builtin/unused/albedo".to_string(), fake_png);

        let bytes =
            export_scene_mesh_to_glb_with_textures(&mesh, &SunIR::default(), Some(&tex_map))
                .expect("glb");
        let json_len = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
        let v: serde_json::Value = serde_json::from_slice(&bytes[20..20 + json_len]).expect("json");
        let images = v["images"].as_array().expect("images");
        assert_eq!(images.len(), 3, "unused texture must not be embedded");
        for img in images {
            let bv_idx = img["bufferView"].as_u64().unwrap() as usize;
            let bv = &v["bufferViews"][bv_idx];
            assert!(bv.get("target").is_none());
            assert_eq!(bv["byteOffset"].as_u64().unwrap() % 4, 0);
        }

        let brick_mat = v["materials"]
            .as_array()
            .unwrap()
            .iter()
            .find(|m| m["extras"]["estisketch_style"] == "brick")
            .expect("brick mat");
        assert_eq!(
            brick_mat["extras"]["estisketch_albedo_texture_is_tinted"],
            false
        );
        assert_eq!(
            brick_mat["pbrMetallicRoughness"]["baseColorFactor"],
            json!([1.0, 1.0, 1.0, 1.0])
        );
        assert_eq!(brick_mat["pbrMetallicRoughness"]["roughnessFactor"], 1.0);
        assert!(brick_mat["pbrMetallicRoughness"]["metallicRoughnessTexture"].is_object());
        assert!(brick_mat["normalTexture"].is_object());
        assert!(
            brick_mat["pbrMetallicRoughness"]["baseColorTexture"]["extensions"]
                ["KHR_texture_transform"]
                .is_object()
        );
    }
}
