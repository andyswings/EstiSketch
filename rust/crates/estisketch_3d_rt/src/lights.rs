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

/// Power-weighted importance sampler over all visible emissive triangles in a scene.
#[derive(Clone, Debug, Default)]
pub struct EmissiveLightSet {
    tris: Vec<EmissiveTriangle>,
    cdf: Vec<f32>,
    total_power: f32,
}

impl EmissiveLightSet {
    /// Collect all visible emissive triangles from `mesh` under `filter`.
    pub fn from_mesh(mesh: &BuiltSceneMesh, filter: &PickFilter) -> Self {
        let mut tris = Vec::new();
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
                let power = area_m2 * mean_emit * PI;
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
}
