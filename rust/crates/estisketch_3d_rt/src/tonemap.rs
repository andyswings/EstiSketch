//! Filmic tone mapping (ACES Filmic, AgX, Reinhard), exposure control, and sRGB RGBA8 encoding.

use std::sync::OnceLock;

use estisketch_3d_core::mesh::linear_to_srgb;
use glam::{Mat3, Vec3};
use serde::{Deserialize, Serialize};

use crate::integrator::{default_gentle_thread_count, detected_cpu_threads};

const SRGB_LUT_SIZE: usize = 4096;
const PARALLEL_TONEMAP_MIN_PIXELS: usize = 131_072;

fn srgb_lut() -> &'static [u8; SRGB_LUT_SIZE + 1] {
    static LUT: OnceLock<[u8; SRGB_LUT_SIZE + 1]> = OnceLock::new();
    LUT.get_or_init(|| {
        let mut table = [0u8; SRGB_LUT_SIZE + 1];
        for (i, slot) in table.iter_mut().enumerate() {
            let linear = (i as f32) / (SRGB_LUT_SIZE as f32);
            *slot = (linear_to_srgb(linear).clamp(0.0, 1.0) * 255.0).round() as u8;
        }
        table
    })
}

#[inline]
fn linear_to_srgb_u8_fast(linear: f32) -> u8 {
    let clamped = if linear.is_finite() {
        linear.clamp(0.0, 1.0)
    } else {
        0.0
    };
    let idx = (clamped * (SRGB_LUT_SIZE as f32) + 0.5) as usize;
    srgb_lut()[idx.min(SRGB_LUT_SIZE)]
}

/// Selectable HDR-to-display tone mapping curve.
#[derive(Copy, Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum ToneMapper {
    /// Stephen Hill fitted ACES RRT+ODT curve (rich exterior/interior contrast).
    #[default]
    AcesFilmic,
    /// Blender-style AgX inset/sigmoid/outset curve (smooth highlight desaturation).
    AgX,
    /// Classic per-channel Reinhard operator (`x / (1 + x)`).
    Reinhard,
}

impl ToneMapper {
    /// Parse a tone mapper identifier case-insensitively (`aces`, `agx`, `reinhard`).
    pub fn parse(name: &str) -> Result<Self, String> {
        match name.trim().to_lowercase().replace('-', "_").as_str() {
            "aces" | "aces_filmic" | "acesfilmic" => Ok(Self::AcesFilmic),
            "agx" => Ok(Self::AgX),
            "reinhard" => Ok(Self::Reinhard),
            other => Err(format!("Unknown tone mapper '{other}'")),
        }
    }
}

/// Fitted ACES Filmic tone mapping (linear HDR Rec.709 -> linear display `[0, 1]`).
#[inline]
pub fn aces_filmic(rgb: Vec3) -> Vec3 {
    let input = Mat3::from_cols(
        Vec3::new(0.59719, 0.07600, 0.02840),
        Vec3::new(0.35458, 0.90834, 0.13383),
        Vec3::new(0.04823, 0.01566, 0.83777),
    );
    let output = Mat3::from_cols(
        Vec3::new(1.60475, -0.10208, -0.00327),
        Vec3::new(-0.53108, 1.10813, -0.07276),
        Vec3::new(-0.07367, -0.00605, 1.07602),
    );
    let v = input * rgb.max(Vec3::ZERO);
    let a = v * (v + Vec3::splat(0.0245786)) - Vec3::splat(0.0000905);
    let b = v * (0.983729 * v + Vec3::splat(0.432951)) + Vec3::splat(0.238081);
    (output * (a / b)).clamp(Vec3::ZERO, Vec3::ONE)
}

/// AgX filmic tone mapping (linear HDR Rec.709 -> linear display `[0, 1]`).
#[inline]
pub fn agx(rgb: Vec3) -> Vec3 {
    const MIN_EV: f32 = -12.47393;
    const MAX_EV: f32 = 4.026069;

    let inset = Mat3::from_cols(
        Vec3::new(0.842479, 0.0423282, 0.0423757),
        Vec3::new(0.0784336, 0.878469, 0.0784336),
        Vec3::new(0.0792237, 0.0791661, 0.879143),
    );
    let outset = Mat3::from_cols(
        Vec3::new(1.19688, -0.0528969, -0.0529716),
        Vec3::new(-0.0980209, 1.1519, -0.0980435),
        Vec3::new(-0.0990297, -0.0989612, 1.15107),
    );

    let val = (inset * rgb.max(Vec3::ZERO)).max(Vec3::splat(1e-10));
    let log2_v = Vec3::new(val.x.log2(), val.y.log2(), val.z.log2());
    let log_val = ((log2_v - MIN_EV) / (MAX_EV - MIN_EV)).clamp(Vec3::ZERO, Vec3::ONE);
    let x = log_val;
    let x2 = x * x;
    let x4 = x2 * x2;
    let curved =
        (15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4 - 6.868 * x2 * x + 0.4298 * x2 + 0.1191 * x
            - Vec3::splat(0.00232))
        .clamp(Vec3::ZERO, Vec3::ONE);
    let srgb_encoded = (outset * curved).clamp(Vec3::ZERO, Vec3::ONE);
    Vec3::new(
        srgb_encoded.x.powf(2.2),
        srgb_encoded.y.powf(2.2),
        srgb_encoded.z.powf(2.2),
    )
}

/// Classic Reinhard tone mapping (`x / (1 + x)`).
#[inline]
pub fn reinhard(rgb: Vec3) -> Vec3 {
    let clean = rgb.max(Vec3::ZERO);
    clean / (Vec3::ONE + clean)
}

/// Apply linear exposure `gain` and `mapper` to linear HDR RGB, returning linear display `[0, 1]`.
#[inline]
pub fn apply_tone_map_with_gain(rgb: Vec3, mapper: ToneMapper, gain: f32) -> Vec3 {
    let clean = Vec3::new(
        if rgb.x.is_finite() {
            rgb.x.max(0.0) * gain
        } else {
            0.0
        },
        if rgb.y.is_finite() {
            rgb.y.max(0.0) * gain
        } else {
            0.0
        },
        if rgb.z.is_finite() {
            rgb.z.max(0.0) * gain
        } else {
            0.0
        },
    );
    match mapper {
        ToneMapper::AcesFilmic => aces_filmic(clean),
        ToneMapper::AgX => agx(clean),
        ToneMapper::Reinhard => reinhard(clean),
    }
}

/// Apply exposure (`2^exposure_ev`) and `mapper` to linear HDR RGB, returning linear display `[0, 1]`.
#[inline]
pub fn apply_tone_map(rgb: Vec3, mapper: ToneMapper, exposure_ev: f32) -> Vec3 {
    let gain = 2.0_f32.powf(exposure_ev.clamp(-10.0, 10.0));
    apply_tone_map_with_gain(rgb, mapper, gain)
}

#[inline]
fn encode_pixel_chunk(src: &[[f32; 3]], dst: &mut [u8], mapper: ToneMapper, gain: f32) {
    for (&[r, g, b], out_px) in src.iter().zip(dst.as_chunks_mut::<4>().0) {
        let mapped = apply_tone_map_with_gain(Vec3::new(r, g, b), mapper, gain);
        out_px[0] = linear_to_srgb_u8_fast(mapped.x);
        out_px[1] = linear_to_srgb_u8_fast(mapped.y);
        out_px[2] = linear_to_srgb_u8_fast(mapped.z);
        out_px[3] = 255;
    }
}

/// Tone-map and sRGB-encode a linear HDR framebuffer into tightly packed RGBA8 pixels.
pub fn encode_rgba8(hdr_rgb: &[[f32; 3]], mapper: ToneMapper, exposure_ev: f32) -> Vec<u8> {
    let gain = 2.0_f32.powf(if exposure_ev.is_finite() {
        exposure_ev.clamp(-10.0, 10.0)
    } else {
        0.0
    });
    let mut rgba = vec![0u8; hdr_rgb.len() * 4];
    if hdr_rgb.len() < PARALLEL_TONEMAP_MIN_PIXELS {
        encode_pixel_chunk(hdr_rgb, &mut rgba, mapper, gain);
        return rgba;
    }
    let n_threads = default_gentle_thread_count(detected_cpu_threads()).min(4);
    if n_threads <= 1 {
        encode_pixel_chunk(hdr_rgb, &mut rgba, mapper, gain);
        return rgba;
    }
    let pixels_per_band = hdr_rgb.len().div_ceil(n_threads);
    std::thread::scope(|scope| {
        for (src_band, dst_band) in hdr_rgb
            .chunks(pixels_per_band)
            .zip(rgba.chunks_mut(pixels_per_band * 4))
        {
            scope.spawn(move || {
                encode_pixel_chunk(src_band, dst_band, mapper, gain);
            });
        }
    });
    rgba
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn tone_mappers_compress_hdr_monotonically_and_sanitize() {
        assert_eq!(ToneMapper::parse("aces").unwrap(), ToneMapper::AcesFilmic);
        assert_eq!(ToneMapper::parse("agx").unwrap(), ToneMapper::AgX);
        assert_eq!(ToneMapper::parse("reinhard").unwrap(), ToneMapper::Reinhard);
        assert!(ToneMapper::parse("unknown").is_err());

        for mapper in [
            ToneMapper::AcesFilmic,
            ToneMapper::AgX,
            ToneMapper::Reinhard,
        ] {
            let dark = apply_tone_map(Vec3::splat(0.1), mapper, 0.0);
            let mid = apply_tone_map(Vec3::splat(1.0), mapper, 0.0);
            let bright = apply_tone_map(Vec3::splat(50.0), mapper, 0.0);
            assert!(dark.min_element() >= 0.0 && bright.max_element() <= 1.0);
            assert!(dark.x < mid.x && mid.x < bright.x);

            let boosted = apply_tone_map(Vec3::splat(1.0), mapper, 2.0);
            assert!(boosted.x > mid.x);

            let bad = apply_tone_map(Vec3::new(f32::NAN, -3.0, f32::INFINITY), mapper, 0.0);
            assert!(bad.is_finite() && bad.min_element() >= 0.0);
        }
    }
}
