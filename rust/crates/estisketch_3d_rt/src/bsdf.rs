//! Cook-Torrance microfacet BRDF (Lambertian diffuse + GGX specular), importance sampling,
//! and architectural glass attenuation.

use std::f32::consts::{FRAC_1_PI, TAU};

use glam::Vec3;

use crate::rng::orthonormal_basis;

/// Importance-sampled outgoing BSDF direction, BRDF value, and solid-angle PDF (`1 / sr`).
#[derive(Copy, Clone, Debug)]
pub struct BsdfSample {
    /// Sampled unit outgoing light/bounce direction in world space.
    pub dir: Vec3,
    /// Evaluated BRDF `f_r(v, dir)` (excluding `n.dot(dir)`).
    pub f: Vec3,
    /// Mixture sampling probability density in `1 / sr`.
    pub pdf: f32,
}

/// Dielectric base reflectance `F0` from index of refraction `ior`.
#[inline]
pub fn dielectric_f0(ior: f32) -> f32 {
    let clamped = ior.clamp(1.0, 4.0);
    let r = (clamped - 1.0) / (clamped + 1.0);
    r * r
}

/// Schlick Fresnel approximation for cosine angle `cos_theta` in `0.0..=1.0`.
#[inline]
pub fn fresnel_schlick(cos_theta: f32, f0: Vec3) -> Vec3 {
    let factor = (1.0 - cos_theta.clamp(0.0, 1.0)).powi(5);
    f0 + (Vec3::ONE - f0) * factor
}

/// Trowbridge-Reitz GGX Normal Distribution Function (`alpha = roughness^2`).
#[inline]
pub fn distribution_ggx(n_dot_h: f32, alpha: f32) -> f32 {
    let a = alpha.max(1e-4);
    let a2 = a * a;
    let denom = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    a2 * FRAC_1_PI / (denom * denom).max(1e-7)
}

/// Smith-GGX height-uncorrelated masking-shadowing term (`G1(v) * G1(l)`).
#[inline]
pub fn geometry_smith_ggx(n_dot_v: f32, n_dot_l: f32, alpha: f32) -> f32 {
    let a = alpha.max(1e-4);
    let a2 = a * a;
    let g1 = |ndot: f32| {
        let nd = ndot.max(1e-5);
        (2.0 * nd) / (nd + (a2 + (1.0 - a2) * nd * nd).sqrt())
    };
    g1(n_dot_v) * g1(n_dot_l)
}

/// Evaluate Cook-Torrance microfacet BRDF `f_r(v, l)` (without the `n.dot(l)` cosine factor).
///
/// Both `v` (toward viewer) and `l` (toward light) must be normalized and point into the
/// positive hemisphere around unit normal `n`. Returns `Vec3::ZERO` if either lies below.
pub fn evaluate_cook_torrance(
    n: Vec3,
    v: Vec3,
    l: Vec3,
    albedo_linear: Vec3,
    roughness: f32,
    metallic: f32,
    ior: f32,
) -> Vec3 {
    let n_dot_v = n.dot(v);
    let n_dot_l = n.dot(l);
    if n_dot_v <= 0.0 || n_dot_l <= 0.0 {
        return Vec3::ZERO;
    }
    let h_raw = v + l;
    if h_raw.length_squared() <= 1e-8 {
        return Vec3::ZERO;
    }
    let h = h_raw.normalize();
    let n_dot_h = n.dot(h).max(0.0);
    let v_dot_h = v.dot(h).max(0.0);

    let rough = roughness.clamp(0.04, 1.0);
    let alpha = rough * rough;
    let metal = metallic.clamp(0.0, 1.0);
    let f0 = Vec3::splat(dielectric_f0(ior)).lerp(albedo_linear, metal);

    let d = distribution_ggx(n_dot_h, alpha);
    let g = geometry_smith_ggx(n_dot_v, n_dot_l, alpha);
    let f = fresnel_schlick(v_dot_h, f0);

    let spec = (d * g * f) / (4.0 * n_dot_v * n_dot_l).max(1e-6);
    let kd = (Vec3::ONE - f) * (1.0 - metal);
    let diffuse = kd * albedo_linear * FRAC_1_PI;
    diffuse + spec
}

#[inline]
fn specular_lobe_prob(n_dot_v: f32, albedo_linear: Vec3, metallic: f32, ior: f32) -> f32 {
    let metal = metallic.clamp(0.0, 1.0);
    let f0 = Vec3::splat(dielectric_f0(ior)).lerp(albedo_linear, metal);
    fresnel_schlick(n_dot_v, f0).max_element().clamp(0.08, 0.95)
}

/// Sample a cosine-weighted direction on the positive unit hemisphere around `n`.
pub fn sample_cosine_hemisphere(n: Vec3, u1: f32, u2: f32) -> Vec3 {
    let r = u1.clamp(0.0, 1.0).sqrt();
    let phi = TAU * u2.clamp(0.0, 1.0);
    let (sp, cp) = phi.sin_cos();
    let z = (1.0 - r * r).max(0.0).sqrt();
    let (t, b) = orthonormal_basis(n);
    (t * (r * cp) + b * (r * sp) + n * z).normalize_or_zero()
}

/// Sample a GGX microfacet half-vector `h` around unit normal `n` for `alpha = roughness^2`.
pub fn sample_ggx_half_vector(n: Vec3, alpha: f32, u1: f32, u2: f32) -> Vec3 {
    let a = alpha.max(1e-4);
    let a2 = a * a;
    let u1c = u1.clamp(0.0, 0.999_999);
    let cos_theta = ((1.0 - u1c) / (1.0 + (a2 - 1.0) * u1c)).max(0.0).sqrt();
    let sin_theta = (1.0 - cos_theta * cos_theta).max(0.0).sqrt();
    let phi = TAU * u2.clamp(0.0, 1.0);
    let (sp, cp) = phi.sin_cos();
    let (t, b) = orthonormal_basis(n);
    (t * (sin_theta * cp) + b * (sin_theta * sp) + n * cos_theta).normalize_or_zero()
}

/// Evaluate the mixture PDF (`1 / sr`) used by [`sample_cook_torrance`].
pub fn pdf_cook_torrance(
    n: Vec3,
    v: Vec3,
    l: Vec3,
    albedo_linear: Vec3,
    roughness: f32,
    metallic: f32,
    ior: f32,
) -> f32 {
    let n_dot_v = n.dot(v);
    let n_dot_l = n.dot(l);
    if n_dot_v <= 0.0 || n_dot_l <= 0.0 {
        return 0.0;
    }
    let h_raw = v + l;
    if h_raw.length_squared() <= 1e-8 {
        return 0.0;
    }
    let h = h_raw.normalize();
    let n_dot_h = n.dot(h).max(0.0);
    let v_dot_h = v.dot(h).max(0.0);

    let rough = roughness.clamp(0.04, 1.0);
    let alpha = rough * rough;
    let p_spec = specular_lobe_prob(n_dot_v, albedo_linear, metallic, ior);
    let pdf_spec = distribution_ggx(n_dot_h, alpha) * n_dot_h / (4.0 * v_dot_h).max(1e-6);
    let pdf_diff = n_dot_l * FRAC_1_PI;
    p_spec * pdf_spec + (1.0 - p_spec) * pdf_diff
}

/// Importance-sample the Cook-Torrance microfacet BRDF (mixture of GGX specular and cosine diffuse).
#[allow(clippy::too_many_arguments)]
pub fn sample_cook_torrance(
    n: Vec3,
    v: Vec3,
    albedo_linear: Vec3,
    roughness: f32,
    metallic: f32,
    ior: f32,
    u0: f32,
    u1: f32,
    u2: f32,
) -> Option<BsdfSample> {
    let n_dot_v = n.dot(v);
    if n_dot_v <= 0.0 {
        return None;
    }
    let rough = roughness.clamp(0.04, 1.0);
    let alpha = rough * rough;
    let p_spec = specular_lobe_prob(n_dot_v, albedo_linear, metallic, ior);

    let l = if u0 < p_spec {
        let h = sample_ggx_half_vector(n, alpha, u1, u2);
        (2.0 * v.dot(h) * h - v).normalize_or_zero()
    } else {
        sample_cosine_hemisphere(n, u1, u2)
    };
    if n.dot(l) <= 1e-5 {
        return None;
    }
    let pdf = pdf_cook_torrance(n, v, l, albedo_linear, roughness, metallic, ior);
    if pdf <= 1e-6 {
        return None;
    }
    let f = evaluate_cook_torrance(n, v, l, albedo_linear, roughness, metallic, ior);
    Some(BsdfSample { dir: l, f, pdf })
}

/// Per-face transparent shadow-ray attenuation factor for thin-walled architectural glass.
///
/// Window panes and shower enclosures in `estisketch_3d_core` are modeled as closed two-sided
/// thin boxes, so shadow rays intersect two faces per pane. Taking the square root of the full
/// pane transmission factor guarantees order-independent total transmittance `pane_t` per pane.
pub fn glass_shadow_transmittance_per_face(
    tint_linear: Vec3,
    transmission: f32,
    ior: f32,
    abs_cos_theta: f32,
) -> Vec3 {
    let pane_tint = Vec3::ONE.lerp(tint_linear.clamp(Vec3::splat(0.15), Vec3::ONE), 0.35);
    let f = fresnel_schlick(
        abs_cos_theta.clamp(0.0, 1.0),
        Vec3::splat(dielectric_f0(ior)),
    )
    .x;
    let pane_t = (pane_tint * (1.0 - f) * transmission.clamp(0.0, 0.99))
        .clamp(Vec3::ZERO, Vec3::splat(0.99));
    Vec3::new(pane_t.x.sqrt(), pane_t.y.sqrt(), pane_t.z.sqrt())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cook_torrance_respects_hemisphere_and_roughness_bounds() {
        let n = Vec3::Z;
        let v = Vec3::new(0.0, -0.5, 0.866).normalize();
        let l_good = Vec3::new(0.0, 0.5, 0.866).normalize();
        let l_back = Vec3::new(0.0, 0.5, -0.2).normalize();

        assert_eq!(
            evaluate_cook_torrance(n, v, l_back, Vec3::splat(0.8), 0.5, 0.0, 1.5),
            Vec3::ZERO
        );
        for rough in [0.04, 0.5, 1.0] {
            for metal in [0.0, 1.0] {
                let brdf = evaluate_cook_torrance(
                    n,
                    v,
                    l_good,
                    Vec3::new(0.8, 0.5, 0.3),
                    rough,
                    metal,
                    1.5,
                );
                assert!(brdf.is_finite() && brdf.min_element() >= 0.0);
                assert!(brdf.length() > 0.0);
            }
        }
    }

    #[test]
    fn glass_shadow_per_face_squared_equals_pane_transmittance() {
        let per_face =
            glass_shadow_transmittance_per_face(Vec3::new(0.4, 0.7, 0.9), 0.88, 1.5, 0.9);
        assert!(per_face.min_element() > 0.0 && per_face.max_element() < 1.0);
        let two_faces = per_face * per_face;
        assert!(two_faces.z > 0.7 && two_faces.z < 0.9);
    }

    #[test]
    fn sample_cook_torrance_stays_in_hemisphere_and_matches_pdf() {
        let n = Vec3::Z;
        let v = Vec3::new(0.2, -0.4, 0.9).normalize();
        let albedo = Vec3::new(0.7, 0.6, 0.5);
        for (i, u0) in [0.02, 0.5, 0.95].iter().enumerate() {
            let s = sample_cook_torrance(
                n,
                v,
                albedo,
                0.35,
                0.2,
                1.5,
                *u0,
                (i as f32 + 0.3) * 0.27,
                0.61,
            )
            .expect("valid sample");
            assert!((s.dir.length() - 1.0).abs() < 1e-4);
            assert!(n.dot(s.dir) > 0.0);
            assert!(s.pdf > 0.0 && s.f.is_finite());
            let pdf_check = pdf_cook_torrance(n, v, s.dir, albedo, 0.35, 0.2, 1.5);
            assert!((s.pdf - pdf_check).abs() < 1e-5);
        }
    }
}
