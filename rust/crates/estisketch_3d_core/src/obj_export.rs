//! Spec-compliant Wavefront `.obj` + `.mtl` exporter for compiled EstiSketch meshes.
//!
//! Converts EstiSketch **Z-up** meters `(x, y, z)` to standard Y-up meters
//! `(x, z, -y)` on vertices and normals, preserving right-handed CCW winding
//! (matching [`crate::glb_export`]).

use std::collections::HashMap;
use std::fmt::Write as _;
use std::fs::File;
use std::io::Write as _;
use std::path::Path;

use crate::mesh::{BuiltSceneMesh, MaterialDef, MaterialKey};

fn to_obj_vec3(v: [f32; 3]) -> [f32; 3] {
    [v[0], v[2], -v[1]]
}

fn sanitize_token(raw: &str, fallback: &str) -> String {
    let mut out = String::with_capacity(raw.len());
    for ch in raw.chars() {
        if ch.is_ascii_alphanumeric() || ch == '_' || ch == '-' {
            out.push(ch);
        } else if !out.ends_with('_') {
            out.push('_');
        }
    }
    let trimmed = out.trim_matches('_');
    if trimmed.is_empty() {
        fallback.to_string()
    } else {
        trimmed.to_string()
    }
}

fn format_mtl_entry(mat_name: &str, mat: &MaterialDef) -> String {
    let [r, g, b, a] = mat.base_color;
    let r = r.clamp(0.0, 1.0);
    let g = g.clamp(0.0, 1.0);
    let b = b.clamp(0.0, 1.0);
    let rough = mat.roughness.clamp(0.0, 1.0);
    let metal = mat.metallic.clamp(0.0, 1.0);

    // Subtle ambient fill paired with metal-weighted specular highlight.
    let ka = [r * 0.15, g * 0.15, b * 0.15];
    let spec_scalar = 0.04 + (1.0 - rough) * 0.35;
    let ks = [
        spec_scalar * (1.0 - metal) + r * metal,
        spec_scalar * (1.0 - metal) + g * metal,
        spec_scalar * (1.0 - metal) + b * metal,
    ];
    let ns = ((1.0 - rough).powi(2) * 900.0).clamp(2.0, 1000.0);
    let is_trans = mat.transparent || a < 0.99;
    let opacity = if is_trans { a.clamp(0.05, 0.95) } else { 1.0 };
    let illum = if is_trans { 4 } else { 2 };

    let mut out = String::new();
    let _ = writeln!(out, "newmtl {mat_name}");
    let _ = writeln!(out, "Ka {:.4} {:.4} {:.4}", ka[0], ka[1], ka[2]);
    let _ = writeln!(out, "Kd {:.4} {:.4} {:.4}", r, g, b);
    let _ = writeln!(out, "Ks {:.4} {:.4} {:.4}", ks[0], ks[1], ks[2]);
    let _ = writeln!(out, "Ns {:.2}", ns);
    let _ = writeln!(out, "d {:.4}", opacity);
    let [er, eg, eb] = mat.emission;
    if er > 1e-4 || eg > 1e-4 || eb > 1e-4 {
        let _ = writeln!(out, "Ke {:.4} {:.4} {:.4}", er, eg, eb);
    }
    let _ = writeln!(out, "illum {illum}\n");
    out
}

/// Build Wavefront `.obj` and companion `.mtl` text payloads from `mesh`.
///
/// `mtl_filename` should be a basename (no directory prefix) written on the `mtllib` line.
pub fn build_obj_and_mtl(mesh: &BuiltSceneMesh, mtl_filename: &str) -> (String, String) {
    let mut obj = String::new();
    let mut mtl = String::new();
    let _ = writeln!(obj, "# EstiSketch 3D OBJ Export — units: meters, Y-up");
    let _ = writeln!(mtl, "# EstiSketch 3D MTL Export");
    if !mtl_filename.trim().is_empty() {
        let _ = writeln!(obj, "mtllib {}", mtl_filename.trim());
    }
    obj.push('\n');

    let mut mat_map: HashMap<MaterialKey, String> = HashMap::new();
    let mut next_mat_idx = 0usize;
    let mut vertex_offset = 1usize; // OBJ face indices are 1-based.

    for part in &mesh.parts {
        if part.vertices.is_empty() || part.indices.len() < 3 {
            continue;
        }
        let key = part.material.quant_key();
        let mat_name = if let Some(existing) = mat_map.get(&key) {
            existing.clone()
        } else {
            let slug = sanitize_token(&part.material.name, "material");
            let name = format!("mat_{next_mat_idx}_{slug}");
            next_mat_idx += 1;
            mtl.push_str(&format_mtl_entry(&name, &part.material));
            mat_map.insert(key, name.clone());
            name
        };

        let obj_name = format!(
            "{}_{}",
            sanitize_token(&part.entity_kind, "part"),
            sanitize_token(&part.entity_id, "item")
        );
        let group_name = sanitize_token(&part.sub_part, "mesh");

        let _ = writeln!(obj, "o {obj_name}");
        let _ = writeln!(obj, "g {group_name}");
        let _ = writeln!(obj, "usemtl {mat_name}");

        for v in &part.vertices {
            let p = to_obj_vec3(v.pos);
            let _ = writeln!(obj, "v {:.6} {:.6} {:.6}", p[0], p[1], p[2]);
        }
        for v in &part.vertices {
            let _ = writeln!(obj, "vt {:.6} {:.6}", v.uv[0], v.uv[1]);
        }
        for v in &part.vertices {
            let n = to_obj_vec3(v.normal);
            let _ = writeln!(obj, "vn {:.6} {:.6} {:.6}", n[0], n[1], n[2]);
        }

        for tri in part.indices.as_chunks::<3>().0 {
            let i0 = vertex_offset + tri[0] as usize;
            let i1 = vertex_offset + tri[1] as usize;
            let i2 = vertex_offset + tri[2] as usize;
            let _ = writeln!(obj, "f {i0}/{i0}/{i0} {i1}/{i1}/{i1} {i2}/{i2}/{i2}");
        }
        obj.push('\n');
        vertex_offset += part.vertices.len();
    }

    (obj, mtl)
}

/// Write a compiled [`BuiltSceneMesh`] to `obj_path` with a companion `<stem>.mtl` file.
///
/// Returns the number of bytes written to `obj_path`.
pub fn write_obj_file(obj_path: &Path, mesh: &BuiltSceneMesh) -> Result<usize, String> {
    let stem = obj_path
        .file_stem()
        .and_then(|s| s.to_str())
        .filter(|s| !s.is_empty())
        .ok_or_else(|| format!("Invalid OBJ output path '{}'", obj_path.display()))?;
    let mtl_filename = format!("{stem}.mtl");
    let mtl_path = obj_path.with_file_name(&mtl_filename);

    if let Some(parent) = obj_path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent)
                .map_err(|e| format!("Failed to create directory '{}': {e}", parent.display()))?;
        }
    }

    let (obj_text, mtl_text) = build_obj_and_mtl(mesh, &mtl_filename);

    let mut mtl_file = File::create(&mtl_path)
        .map_err(|e| format!("Failed to create '{}': {e}", mtl_path.display()))?;
    mtl_file
        .write_all(mtl_text.as_bytes())
        .map_err(|e| format!("Failed to write '{}': {e}", mtl_path.display()))?;

    let mut obj_file = File::create(obj_path)
        .map_err(|e| format!("Failed to create '{}': {e}", obj_path.display()))?;
    let bytes = obj_text.as_bytes();
    obj_file
        .write_all(bytes)
        .map_err(|e| format!("Failed to write '{}': {e}", obj_path.display()))?;
    Ok(bytes.len())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::materials::{glass_material, wall_finish_material};
    use crate::mesh::{MeshBuilder, PartFlags};
    use glam::Vec3;

    fn sample_mesh() -> BuiltSceneMesh {
        let mut wall_mb = MeshBuilder::new();
        wall_mb.push_tri(
            Vec3::new(0.0, 2.0, 3.0),
            Vec3::new(1.0, 2.0, 3.0),
            Vec3::new(1.0, 2.0, 4.0),
            [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]],
        );
        let wall_mat = wall_finish_material("Drywall", None);
        let p1 = wall_mb
            .into_part(
                "wall_1",
                "wall",
                "lvl_1",
                "LeftFace",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: true,
                },
                wall_mat.clone(),
            )
            .unwrap();

        let mut wall_mb2 = MeshBuilder::new();
        wall_mb2.push_tri(
            Vec3::new(2.0, 0.0, 0.0),
            Vec3::new(3.0, 0.0, 0.0),
            Vec3::new(3.0, 1.0, 0.0),
            [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]],
        );
        let p2 = wall_mb2
            .into_part(
                "wall_2",
                "wall",
                "lvl_1",
                "RightFace",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: true,
                },
                wall_mat,
            )
            .unwrap();

        let mut glass_mb = MeshBuilder::new();
        glass_mb.push_tri(
            Vec3::new(0.0, 0.0, 1.0),
            Vec3::new(1.0, 0.0, 1.0),
            Vec3::new(1.0, 0.0, 2.0),
            [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]],
        );
        let p3 = glass_mb
            .into_part(
                "win_1",
                "opening",
                "lvl_1",
                "Glass",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: false,
                },
                glass_material(),
            )
            .unwrap();

        let mut mesh = BuiltSceneMesh {
            parts: vec![p1, p2, p3],
            ..BuiltSceneMesh::default()
        };
        mesh.recompute_bounds();
        mesh
    }

    #[test]
    fn obj_export_converts_y_up_offsets_indices_and_deduplicates_materials() {
        let mesh = sample_mesh();
        let (obj, mtl) = build_obj_and_mtl(&mesh, "house.mtl");

        assert!(obj.contains("mtllib house.mtl"));
        // First vertex (0, 2, 3) Z-up -> (0, 3, -2) Y-up.
        assert!(obj.contains("v 0.000000 3.000000 -2.000000"));
        // Cumulative 1-based face indices across 3 triangles (3 verts each).
        assert!(obj.contains("f 1/1/1 2/2/2 3/3/3"));
        assert!(obj.contains("f 4/4/4 5/5/5 6/6/6"));
        assert!(obj.contains("f 7/7/7 8/8/8 9/9/9"));
        // Two walls share one material; glass has a second material with opacity < 1.0.
        assert_eq!(mtl.matches("newmtl ").count(), 2);
        assert!(mtl.contains("illum 4"));
        assert!(mtl.contains("d 0.3600"));
    }

    #[test]
    fn write_obj_file_writes_companion_mtl() {
        let mesh = sample_mesh();
        let tmp = std::env::temp_dir().join(format!("estisketch_obj_test_{}", std::process::id()));
        let obj_path = tmp.join("plan.obj");
        let bytes = write_obj_file(&obj_path, &mesh).unwrap();
        assert!(bytes > 50);
        assert!(obj_path.is_file());
        let mtl_path = tmp.join("plan.mtl");
        assert!(mtl_path.is_file());
        let obj_contents = std::fs::read_to_string(&obj_path).unwrap();
        assert!(obj_contents.contains("mtllib plan.mtl"));
        let _ = std::fs::remove_dir_all(&tmp);
    }
}
