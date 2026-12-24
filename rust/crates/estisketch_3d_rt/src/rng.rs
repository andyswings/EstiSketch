//! Deterministic per-pixel/per-sample PRNG and orthonormal basis utilities.

use glam::Vec3;

/// Deterministic 64-bit SplitMix64 random number generator for parallel tile rendering.
#[derive(Copy, Clone, Debug)]
pub struct Rng {
    state: u64,
}

impl Rng {
    /// Seed a generator directly from a 64-bit integer.
    pub fn from_seed(seed: u64) -> Self {
        let mut s = seed ^ 0x9E37_79B9_7F4A_7C15;
        let _ = splitmix64(&mut s);
        Self { state: s }
    }

    /// Construct a deterministic per-pixel, per-sample generator independent of tile scheduling.
    pub fn for_pixel(x: u32, y: u32, sample: u32, seed: u64) -> Self {
        let mut s = seed
            ^ ((x as u64).wrapping_mul(0xD6E8_FEB8_6659_FD93))
            ^ ((y as u64).wrapping_mul(0xA5A3_564E_27F8_862D))
            ^ ((sample as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15));
        let _ = splitmix64(&mut s);
        let _ = splitmix64(&mut s);
        Self { state: s }
    }

    /// Generate a uniform pseudo-random `u32`.
    #[inline]
    pub fn next_u32(&mut self) -> u32 {
        (splitmix64(&mut self.state) >> 32) as u32
    }

    /// Generate a uniform `f32` in `[0.0, 1.0)`.
    #[inline]
    pub fn next_f32(&mut self) -> f32 {
        let bits = self.next_u32() >> 8;
        (bits as f32) * (1.0 / 16_777_216.0)
    }

    /// Uniformly sample a unit direction within a cone around unit `axis` with `cos(half_angle) >= cos_max`.
    pub fn sample_cone(&mut self, axis: Vec3, cos_max: f32) -> Vec3 {
        let cos_limit = cos_max.clamp(-1.0, 1.0);
        if cos_limit >= 0.999_999 {
            return axis.normalize_or_zero();
        }
        let u1 = self.next_f32();
        let u2 = self.next_f32();
        let cos_theta = 1.0 - u1 * (1.0 - cos_limit);
        let sin_theta = (1.0 - cos_theta * cos_theta).max(0.0).sqrt();
        let phi = std::f32::consts::TAU * u2;
        let (sp, cp) = phi.sin_cos();
        let (t, b) = orthonormal_basis(axis);
        (t * (sin_theta * cp) + b * (sin_theta * sp) + axis * cos_theta).normalize_or_zero()
    }
}

#[inline]
fn splitmix64(state: &mut u64) -> u64 {
    *state = state.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = *state;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// Construct an orthonormal tangent/bitangent pair `(tangent, bitangent)` for unit normal `n`.
#[inline]
pub fn orthonormal_basis(n: Vec3) -> (Vec3, Vec3) {
    let sign = if n.z >= 0.0 { 1.0 } else { -1.0 };
    let a = -1.0 / (sign + n.z);
    let b = n.x * n.y * a;
    let tangent = Vec3::new(1.0 + sign * n.x * n.x * a, sign * b, -sign * n.x);
    let bitangent = Vec3::new(b, sign + n.y * n.y * a, -n.y);
    (tangent, bitangent)
}
