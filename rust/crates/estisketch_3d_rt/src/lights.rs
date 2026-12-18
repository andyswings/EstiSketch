//! Emissive surface light extraction and power-weighted triangle sampling (NEE).
//!
//! Coordinates, areas, and distances are in **meters** (Z-up world space).

use std::f32::consts::PI;

use estisketch_3d_core::{is_part_visible, BuiltSceneMesh, PickFilter};
use glam::Vec3;

/// Single visible emissive triangle extracted from a compiled [`BuiltSceneMesh`].
#[derive(Clone, Debug)]
pub struct EmissiveTriangle {
    /// Index of the owning part in [`BuiltSceneMesh::parts`].
    pub part_index: usize,
    /// Original triangle index inside the owning part.
    pub tri_index: u32,
    /// Triangle vertices `[v0, v1, v2]` in world **meters**.
    pub v0: Vec3,
    pub v1: Vec3,
    pub v2: Vec3,
    /// Outward unit geometric normal.
    pub normal: Vec3,
    /// Surface area in **square meters**.
    pub area_m2: f32,
    /// Linear-light RGB emission radiance.
    pub emission: Vec3,
    /// Scalar radiant power weight (`area_m2 * mean_emission * pi`).
    pub power: f32,
}

/// Importance-sampled point on an [`EmissiveTriangle`] with area PDF (`1 / m^2`).
#[derive(Copy, Clone, Debug)]
pub struct LightSample {
    /// Sampled world point in **meters**.
    pub pos: Vec3,
    /// Unit surface normal at `pos`.
    pub normal: Vec3,
    /// Linear-light RGB emissive radiance.
    pub emission: Vec3,
    /// Area probability density (`total_power` normalized).
    pub pdf_area: f32,
    /// Owning part index in [`BuiltSceneMesh::parts`] (for shadow self-hit exclusion).
    pub part_index: usize,
    /// Owning triangle index (for shadow self-hit exclusion).
    pub tri_index: u32,
}

/// Aggregated emissive surface part metadata for distance/hemisphere-aware sampling.
#[derive(Clone, Debug)]
struct EmissivePart {
    center: Vec3,
    radius: f32,
    total_power: f32,
    tri_start: usize,
    tri_end: usize,
    local_cdf: Vec<f32>,
}

/// Power-weighted importance sampler over all visible emissive triangles in a scene.
#[derive(Clone, Debug, Default)]
pub struct EmissiveLightSet {
    tris: Vec<EmissiveTriangle>,
    parts: Vec<EmissivePart>,
    cdf: Vec<f32>,
    total_power: f32,
}

fn part_near_weight(part: &EmissivePart, pos: Vec3, normal: Vec3) -> f32 {
    let to_part = part.center - pos;
    if to_part.dot(normal) + part.radius <= 1e-4 {
        return 0.0;
    }
    let dist_sq = to_part.length_squared();
    let floor_penalty = if to_part.z.abs() > 2.8 { 0.05 } else { 1.0 };
    part.total_power * floor_penalty / (dist_sq + part.radius.max(0.25).powi(2))
}

impl EmissiveLightSet {
    /// Collect all visible emissive triangles from `mesh` under `filter`.
    pub fn from_mesh(mesh: &BuiltSceneMesh, filter: &PickFilter) -> Self {
        let mut tris = Vec::new();
        let mut parts = Vec::new();
        for (part_index, part) in mesh.parts().iter().enumerate() {
            let mat = part.material();
            if !mat.is_emissive() {
                continue;
            }
            if !is_part_visible(
                &part.level_id,
                part.is_roof_or_ceiling,
                part.z_min_m,
                part.z_max_m,
                filter,
            ) {
                continue;
            }
            let pbr = mat.pbr_params();
            let emission = Vec3::from_array(pbr.emission);
            let mean_emit = (emission.x + emission.y + emission.z) / 3.0;
            if mean_emit <= 1e-6 {
                continue;
            }

            let part_tri_start = tris.len();
            let mut area_sum = 0.0f32;
            let mut centroid_sum = Vec3::ZERO;
            let mut part_power = 0.0f32;
            let thin_ceiling = part.is_roof_or_ceiling && (part.z_max_m - part.z_min_m) < 0.08;

            for (tri_idx, &[i0, i1, i2]) in part.triangles().iter().enumerate() {
                let (Some(a), Some(b), Some(c)) = (
                    part.vertices().get(i0 as usize),
                    part.vertices().get(i1 as usize),
                    part.vertices().get(i2 as usize),
                ) else {
                    continue;
                };
                let v0 = Vec3::from_array(a.pos);
                let v1 = Vec3::from_array(b.pos);
                let v2 = Vec3::from_array(c.pos);
                let cross = (v1 - v0).cross(v2 - v0);
                let twice_area = cross.length();
                if twice_area <= 1e-8 || !twice_area.is_finite() {
                    continue;
                }
                let area_m2 = 0.5 * twice_area;
                let normal = cross / twice_area;
                // Skip upward top-cap triangles on thin ceiling diffusers buried in ceiling slabs.
                if thin_ceiling && normal.z > 0.7 {
                    continue;
                }
                let power = area_m2 * mean_emit * PI;
                area_sum += area_m2;
                centroid_sum += ((v0 + v1 + v2) / 3.0) * area_m2;
                part_power += power;
                tris.push(EmissiveTriangle {
                    part_index,
                    tri_index: tri_idx as u32,
                    v0,
                    v1,
                    v2,
                    normal,
                    area_m2,
                    emission,
                    power,
                });
            }

            let part_tri_end = tris.len();
            if part_tri_end > part_tri_start && part_power > 0.0 && area_sum > 0.0 {
                let center = centroid_sum / area_sum;
                let mut radius = 0.05f32;
                let mut local_cdf = Vec::with_capacity(part_tri_end - part_tri_start);
                let mut local_accum = 0.0f32;
                for tri in &tris[part_tri_start..part_tri_end] {
                    radius = radius
                        .max(tri.v0.distance(center))
                        .max(tri.v1.distance(center))
                        .max(tri.v2.distance(center));
                    local_accum += tri.power / part_power;
                    local_cdf.push(local_accum);
                }
                if let Some(last) = local_cdf.last_mut() {
                    *last = 1.0;
                }
                parts.push(EmissivePart {
                    center,
                    radius,
                    total_power: part_power,
                    tri_start: part_tri_start,
                    tri_end: part_tri_end,
                    local_cdf,
                });
            }
        }

        let total_power: f32 = tris.iter().map(|t| t.power).sum();
        let mut cdf = Vec::with_capacity(tris.len());
        if total_power > 0.0 {
            let mut accum = 0.0f32;
            for tri in &tris {
                accum += tri.power / total_power;
                cdf.push(accum);
            }
            if let Some(last) = cdf.last_mut() {
                *last = 1.0;
            }
        }

        Self {
            tris,
            parts,
            cdf,
            total_power,
        }
    }

    /// Number of active emissive triangles.
    pub fn len(&self) -> usize {
        self.tris.len()
    }

    /// Return `true` when no emissive triangles are active.
    pub fn is_empty(&self) -> bool {
        self.tris.is_empty()
    }

    /// Total scalar radiant power across all active emitters.
    pub fn total_power(&self) -> f32 {
        self.total_power
    }

    /// Importance-sample a point across the emitter set using three uniform random variates in `[0, 1)`.
    pub fn sample(&self, u0: f32, u1: f32, u2: f32) -> Option<LightSample> {
        if self.tris.is_empty() || self.total_power <= 0.0 {
            return None;
        }
        let u_select = u0.clamp(0.0, 0.999_999);
        let idx = self
            .cdf
            .partition_point(|&c| c <= u_select)
            .min(self.tris.len() - 1);
        let tri = &self.tris[idx];

        let su = u1.clamp(0.0, 1.0).sqrt();
        let b0 = 1.0 - su;
        let b1 = u2.clamp(0.0, 1.0) * su;
        let b2 = (1.0 - b0 - b1).max(0.0);

        let pos = tri.v0 * b0 + tri.v1 * b1 + tri.v2 * b2;
        let select_prob = tri.power / self.total_power;
        let pdf_area = select_prob / tri.area_m2;
        Some(LightSample {
            pos,
            normal: tri.normal,
            emission: tri.emission,
            pdf_area,
            part_index: tri.part_index,
            tri_index: tri.tri_index,
        })
    }

    /// Distance- and hemisphere-weighted fixture sampling for interior multi-room scenes.
    pub fn sample_near(
        &self,
        shade_pos: Vec3,
        shade_normal: Vec3,
        u_part: f32,
        u_tri: f32,
        u1: f32,
        u2: f32,
    ) -> Option<LightSample> {
        if self.parts.is_empty() || self.total_power <= 0.0 {
            return None;
        }
        let mut total_w = 0.0f32;
        for part in &self.parts {
            total_w += part_near_weight(part, shade_pos, shade_normal);
        }
        if total_w <= 1e-12 {
            return None;
        }

        let target = u_part.clamp(0.0, 0.999_999) * total_w;
        let mut accum = 0.0f32;
        let mut chosen_idx = self.parts.len() - 1;
        let mut chosen_w = 0.0f32;
        for (idx, part) in self.parts.iter().enumerate() {
            let w = part_near_weight(part, shade_pos, shade_normal);
            if w <= 0.0 {
                continue;
            }
            chosen_idx = idx;
            chosen_w = w;
            accum += w;
            if accum >= target {
                break;
            }
        }
        if chosen_w <= 0.0 {
            return None;
        }

        let part = &self.parts[chosen_idx];
        let local_count = part.tri_end - part.tri_start;
        let local_u = u_tri.clamp(0.0, 0.999_999);
        let local_idx = part
            .local_cdf
            .partition_point(|&c| c <= local_u)
            .min(local_count - 1);
        let tri = &self.tris[part.tri_start + local_idx];

        let su = u1.clamp(0.0, 1.0).sqrt();
        let b0 = 1.0 - su;
        let b1 = u2.clamp(0.0, 1.0) * su;
        let b2 = (1.0 - b0 - b1).max(0.0);

        let pos = tri.v0 * b0 + tri.v1 * b1 + tri.v2 * b2;
        let p_part = chosen_w / total_w;
        let p_tri = tri.power / part.total_power;
        let pdf_area = (p_part * p_tri) / tri.area_m2;
        Some(LightSample {
            pos,
            normal: tri.normal,
            emission: tri.emission,
            pdf_area,
            part_index: tri.part_index,
            tri_index: tri.tri_index,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use estisketch_3d_core::materials::light_diffuser_material;
    use estisketch_3d_core::mesh::{MeshBuilder, PartFlags};

    #[test]
    fn sample_near_prefers_nearby_same_floor_emitter_and_skips_behind_surface() {
        let mut mb_near = MeshBuilder::new();
        mb_near.push_oriented_box(
            Vec3::new(0.0, 0.0, 2.4),
            0.0,
            Vec3::ZERO,
            Vec3::new(0.2, 0.2, 0.04),
        );
        let mut mb_far = MeshBuilder::new();
        mb_far.push_oriented_box(
            Vec3::new(10.0, 0.0, 2.4),
            0.0,
            Vec3::ZERO,
            Vec3::new(0.2, 0.2, 0.04),
        );
        let mut mb_upstairs = MeshBuilder::new();
        mb_upstairs.push_oriented_box(
            Vec3::new(0.0, 0.0, 5.6),
            0.0,
            Vec3::ZERO,
            Vec3::new(0.2, 0.2, 0.04),
        );
        let flags = PartFlags {
            is_roof_or_ceiling: true,
            is_wall: false,
        };
        let mesh = BuiltSceneMesh {
            parts: vec![
                mb_near
                    .into_part(
                        "near",
                        "fixture",
                        "lvl_1",
                        "Diffuser",
                        flags,
                        light_diffuser_material(),
                    )
                    .unwrap(),
                mb_far
                    .into_part(
                        "far",
                        "fixture",
                        "lvl_1",
                        "Diffuser",
                        flags,
                        light_diffuser_material(),
                    )
                    .unwrap(),
                mb_upstairs
                    .into_part(
                        "up",
                        "fixture",
                        "lvl_2",
                        "Diffuser",
                        flags,
                        light_diffuser_material(),
                    )
                    .unwrap(),
            ],
            ..BuiltSceneMesh::default()
        };
        let lights = EmissiveLightSet::from_mesh(&mesh, &PickFilter::default());
        assert!(!lights.is_empty());

        // Downward-facing shading point below all emitters -> nothing above its horizon
        assert!(lights
            .sample_near(Vec3::new(0.0, 0.0, 0.5), Vec3::NEG_Z, 0.5, 0.5, 0.5, 0.5)
            .is_none());

        // Upward-facing shading point near (0,0,0) -> majority of u_part selects `near` (part 0)
        let mut near_hits = 0;
        for k in 0..20 {
            let u = (k as f32 + 0.5) / 20.0;
            let s = lights
                .sample_near(Vec3::new(0.0, 0.0, 0.0), Vec3::Z, u, 0.5, 0.5, 0.5)
                .expect("sample");
            assert!(s.pdf_area > 0.0 && s.pdf_area.is_finite());
            if s.part_index == 0 {
                near_hits += 1;
            }
        }
        assert!(
            near_hits >= 15,
            "expected near part >= 15/20, got {near_hits}"
        );
    }
}
