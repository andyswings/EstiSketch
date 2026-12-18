//! Exterior window/opening portal importance sampling for interior GI variance reduction.
//!
//! Coordinates, extents, and areas are in centered **meters** (right-handed **Z-up**).

use estisketch_3d_core::{is_part_visible, BuiltSceneMesh, LightPortal, PickFilter};
use glam::Vec3;

/// Sampled point on an exterior [`LightPortal`] quad with area PDF (`1 / m^2`).
#[derive(Copy, Clone, Debug)]
pub struct PortalSample {
    /// World-space sample position in **meters**.
    pub pos: Vec3,
    /// Unit portal plane normal.
    pub normal: Vec3,
    /// Uniform area probability density (`1.0 / total_portal_area_m2`).
    pub pdf_area: f32,
}

/// Area-weighted collection of visible exterior [`LightPortal`] quads.
#[derive(Clone, Debug, Default)]
pub struct PortalSet {
    portals: Vec<LightPortal>,
    cdf: Vec<f32>,
    total_area: f32,
}

impl PortalSet {
    /// Extract all visible exterior light portals from `mesh` under `filter`.
    pub fn from_mesh(mesh: &BuiltSceneMesh, filter: &PickFilter) -> Self {
        let mut portals = Vec::new();
        for p in mesh.portals() {
            if p.area_m2 <= 1e-4 {
                continue;
            }
            let z_min = p.center_m[2] - 0.5 * p.height_m;
            let z_max = p.center_m[2] + 0.5 * p.height_m;
            if !is_part_visible(&p.level_id, false, z_min, z_max, filter) {
                continue;
            }
            portals.push(p.clone());
        }

        let total_area: f32 = portals.iter().map(|p| p.area_m2).sum();
        let mut cdf = Vec::with_capacity(portals.len());
        if total_area > 0.0 {
            let mut accum = 0.0f32;
            for p in &portals {
                accum += p.area_m2 / total_area;
                cdf.push(accum);
            }
            if let Some(last) = cdf.last_mut() {
                *last = 1.0;
            }
        }

        Self {
            portals,
            cdf,
            total_area,
        }
    }

    /// Number of active exterior portals.
    pub fn len(&self) -> usize {
        self.portals.len()
    }

    /// Return `true` when no exterior portals are available.
    pub fn is_empty(&self) -> bool {
        self.portals.is_empty()
    }

    /// Total clear aperture area across all active portals in **square meters**.
    pub fn total_area(&self) -> f32 {
        self.total_area
    }

    /// Uniformly sample a world point across all active portals using `u0, u1, u2` in `[0, 1)`.
    pub fn sample(&self, u0: f32, u1: f32, u2: f32) -> Option<PortalSample> {
        if self.portals.is_empty() || self.total_area <= 0.0 {
            return None;
        }
        let u_sel = u0.clamp(0.0, 0.999_999);
        let idx = self
            .cdf
            .partition_point(|&c| c <= u_sel)
            .min(self.portals.len() - 1);
        let p = &self.portals[idx];

        let center = Vec3::from_array(p.center_m);
        let tu = Vec3::from_array(p.tangent_u);
        let tv = Vec3::from_array(p.tangent_v);
        let su = (u1.clamp(0.0, 1.0) - 0.5) * p.width_m;
        let sv = (u2.clamp(0.0, 1.0) - 0.5) * p.height_m;

        Some(PortalSample {
            pos: center + tu * su + tv * sv,
            normal: Vec3::from_array(p.normal),
            pdf_area: 1.0 / self.total_area,
        })
    }

    /// Evaluate the solid-angle PDF (`1 / sr`) of hitting any portal along `(origin, dir)`.
    ///
    /// Used for Multiple Importance Sampling (MIS) when a BSDF-sampled bounce escapes to the sky.
    pub fn pdf_solid_angle(&self, origin: Vec3, dir: Vec3) -> f32 {
        if self.portals.is_empty() || self.total_area <= 0.0 {
            return 0.0;
        }
        let mut pdf_sum = 0.0f32;
        for p in &self.portals {
            let n = Vec3::from_array(p.normal);
            let denom = dir.dot(n);
            let denom_abs = denom.abs();
            if denom_abs <= 1e-5 {
                continue;
            }
            let center = Vec3::from_array(p.center_m);
            let t = (center - origin).dot(n) / denom;
            if t <= 1e-4 {
                continue;
            }
            let hit_offset = origin + dir * t - center;
            let local_u = hit_offset.dot(Vec3::from_array(p.tangent_u));
            let local_v = hit_offset.dot(Vec3::from_array(p.tangent_v));
            if local_u.abs() <= 0.5 * p.width_m && local_v.abs() <= 0.5 * p.height_m {
                pdf_sum += (t * t) / (denom_abs * self.total_area);
            }
        }
        pdf_sum
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_portal_mesh() -> BuiltSceneMesh {
        BuiltSceneMesh {
            portals: vec![LightPortal {
                opening_id: "win_1".to_string(),
                level_id: "lvl_0".to_string(),
                center_m: [0.0, 2.0, 1.5],
                tangent_u: [1.0, 0.0, 0.0],
                tangent_v: [0.0, 0.0, 1.0],
                normal: [0.0, 1.0, 0.0],
                width_m: 1.5,
                height_m: 1.2,
                area_m2: 1.8,
            }],
            ..BuiltSceneMesh::default()
        }
    }

    #[test]
    fn portal_sample_lies_on_quad_and_solid_angle_pdf_matches_visibility() {
        let mesh = sample_portal_mesh();
        let portals = PortalSet::from_mesh(&mesh, &PickFilter::default());
        assert_eq!(portals.len(), 1);
        assert!((portals.total_area() - 1.8).abs() < 1e-5);

        let sample = portals.sample(0.25, 0.75, 0.25).expect("portal sample");
        assert!((sample.pos.x - 0.375).abs() < 1e-5);
        assert!((sample.pos.y - 2.0).abs() < 1e-5);
        assert!((sample.pos.z - 1.2).abs() < 1e-5);
        assert!((sample.pdf_area - 1.0 / 1.8).abs() < 1e-5);

        let hit_pdf = portals.pdf_solid_angle(Vec3::new(0.0, 0.0, 1.5), Vec3::Y);
        assert!(hit_pdf > 2.0);
        let miss_pdf = portals.pdf_solid_angle(Vec3::new(0.0, 0.0, 1.5), Vec3::X);
        assert_eq!(miss_pdf, 0.0);
    }
}
