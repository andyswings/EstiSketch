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

/// Live post-process grading controls applied to normalized HDR buffers without re-rendering.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct PostProcessSettings {
    /// Photographic exposure compensation in stops (`EV`, default `0.0`).
    pub exposure_ev: f32,
    /// Filmic tone mapping curve (`AcesFilmic`, `AgX`, `Reinhard`).
    pub tone_mapper: ToneMapper,
    /// Soft HDR highlight bloom intensity (`0.0..=1.0`, default `0.0`).
    pub bloom_strength: f32,
    /// White-balance warmth shift (`-1.0` cool .. `+1.0` warm, default `0.0`).
    pub warmth: f32,
    /// Mid-gray contrast factor (`0.5..=1.5`, default `1.0`).
    pub contrast: f32,
}

impl Default for PostProcessSettings {
    fn default() -> Self {
        Self {
            exposure_ev: 0.0,
            tone_mapper: ToneMapper::AcesFilmic,
            bloom_strength: 0.0,
            warmth: 0.0,
            contrast: 1.0,
        }
    }
}

fn compute_half_res_bloom(hdr: &[[f32; 3]], width: usize, height: usize) -> Vec<[f32; 3]> {
    let hw = (width / 2).max(1);
    let hh = (height / 2).max(1);
    let mut bright = vec![[0.0f32; 3]; hw * hh];
    let threshold = 1.15f32;
    for hy in 0..hh {
        let y0 = (hy * 2).min(height - 1);
        let y1 = (hy * 2 + 1).min(height - 1);
        for hx in 0..hw {
            let x0 = (hx * 2).min(width - 1);
            let x1 = (hx * 2 + 1).min(width - 1);
            let mut sum = [0.0f32; 3];
            for &(sx, sy) in &[(x0, y0), (x1, y0), (x0, y1), (x1, y1)] {
                let p = hdr[sy * width + sx];
                let r = if p[0].is_finite() { p[0].max(0.0) } else { 0.0 };
                let g = if p[1].is_finite() { p[1].max(0.0) } else { 0.0 };
                let b = if p[2].is_finite() { p[2].max(0.0) } else { 0.0 };
                sum[0] += r * 0.25;
                sum[1] += g * 0.25;
                sum[2] += b * 0.25;
            }
            let lum = 0.2126 * sum[0] + 0.7152 * sum[1] + 0.0722 * sum[2];
            if lum > threshold {
                let k = ((lum - threshold) / lum.max(1e-4)).clamp(0.0, 1.0);
                bright[hy * hw + hx] = [sum[0] * k, sum[1] * k, sum[2] * k];
            }
        }
    }

    const WEIGHTS: [f32; 5] = [0.227027, 0.1945946, 0.1216216, 0.054054, 0.016216];
    let mut temp = vec![[0.0f32; 3]; hw * hh];
    for hy in 0..hh {
        let row = hy * hw;
        for hx in 0..hw {
            let c0 = bright[row + hx];
            let mut acc = [c0[0] * WEIGHTS[0], c0[1] * WEIGHTS[0], c0[2] * WEIGHTS[0]];
            for (d, &w) in WEIGHTS.iter().enumerate().skip(1) {
                let xp = (hx + d).min(hw - 1);
                let xm = hx.saturating_sub(d);
                let cp = bright[row + xp];
                let cm = bright[row + xm];
                acc[0] += (cp[0] + cm[0]) * w;
                acc[1] += (cp[1] + cm[1]) * w;
                acc[2] += (cp[2] + cm[2]) * w;
            }
            temp[row + hx] = acc;
        }
    }

    let mut blurred = vec![[0.0f32; 3]; hw * hh];
    for hy in 0..hh {
        for hx in 0..hw {
            let c0 = temp[hy * hw + hx];
            let mut acc = [c0[0] * WEIGHTS[0], c0[1] * WEIGHTS[0], c0[2] * WEIGHTS[0]];
            for (d, &w) in WEIGHTS.iter().enumerate().skip(1) {
                let yp = (hy + d).min(hh - 1);
                let ym = hy.saturating_sub(d);
                let cp = temp[yp * hw + hx];
                let cm = temp[ym * hw + hx];
                acc[0] += (cp[0] + cm[0]) * w;
                acc[1] += (cp[1] + cm[1]) * w;
                acc[2] += (cp[2] + cm[2]) * w;
            }
            blurred[hy * hw + hx] = acc;
        }
    }
    blurred
}

#[inline]
fn apply_grade(rgb: Vec3, post: &PostProcessSettings, gain: f32) -> Vec3 {
    let warm = post.warmth.clamp(-1.0, 1.0);
    let wb = Vec3::new(1.0 + warm * 0.22, 1.0 + warm * 0.02, 1.0 - warm * 0.22);
    let mapped = apply_tone_map_with_gain(rgb * wb, post.tone_mapper, gain);
    let contrast = post.contrast.clamp(0.5, 1.5);
    if (contrast - 1.0).abs() <= 1e-4 {
        return mapped;
    }
    // Contrast around linear mid-gray pivot (0.18)
    let pivot = 0.18f32;
    ((mapped - Vec3::splat(pivot)) * contrast + Vec3::splat(pivot)).clamp(Vec3::ZERO, Vec3::ONE)
}

/// Tone-map, apply optional HDR bloom/warmth/contrast grading, and encode into sRGB RGBA8.
pub fn encode_rgba8_post(
    hdr_rgb: &[[f32; 3]],
    width: usize,
    height: usize,
    post: &PostProcessSettings,
) -> Vec<u8> {
    let ev = if post.exposure_ev.is_finite() {
        post.exposure_ev.clamp(-10.0, 10.0)
    } else {
        0.0
    };
    let gain = 2.0_f32.powf(ev);
    let bloom_str = if post.bloom_strength.is_finite() {
        post.bloom_strength.clamp(0.0, 1.0)
    } else {
        0.0
    };
    let use_bloom = bloom_str > 1e-4 && width > 0 && height > 0 && width * height == hdr_rgb.len();
    let bloom_buf = if use_bloom {
        Some(compute_half_res_bloom(hdr_rgb, width, height))
    } else {
        None
    };
    let hw = (width / 2).max(1);
    let hh = (height / 2).max(1);
    let bloom_gain = bloom_str * 0.35;

    let mut rgba = vec![0u8; hdr_rgb.len() * 4];
    for (idx, (&[r, g, b], out_px)) in hdr_rgb.iter().zip(rgba.as_chunks_mut::<4>().0).enumerate() {
        let mut lin = Vec3::new(r, g, b);
        if let Some(ref bbuf) = bloom_buf {
            let py = idx / width;
            let px = idx - py * width;
            let hy = (py / 2).min(hh - 1);
            let hx = (px / 2).min(hw - 1);
            let bp = bbuf[hy * hw + hx];
            lin += Vec3::new(bp[0], bp[1], bp[2]) * bloom_gain;
        }
        let mapped = apply_grade(lin, post, gain);
        out_px[0] = linear_to_srgb_u8_fast(mapped.x);
        out_px[1] = linear_to_srgb_u8_fast(mapped.y);
        out_px[2] = linear_to_srgb_u8_fast(mapped.z);
        out_px[3] = 255;
    }
    rgba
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

    #[test]
    fn post_process_bloom_warmth_and_contrast_behave_as_expected() {
        let w = 16usize;
        let h = 16usize;
        let mut hdr = vec![[0.25f32, 0.25, 0.25]; w * h];
        hdr[8 * w + 8] = [40.0, 40.0, 40.0];

        let base = encode_rgba8_post(&hdr, w, h, &PostProcessSettings::default());
        let bloomed = encode_rgba8_post(
            &hdr,
            w,
            h,
            &PostProcessSettings {
                bloom_strength: 1.0,
                ..PostProcessSettings::default()
            },
        );
        let nbr_off = (8 * w + 10) * 4;
        assert!(bloomed[nbr_off] > base[nbr_off]);

        let warm = encode_rgba8_post(
            &hdr,
            w,
            h,
            &PostProcessSettings {
                warmth: 0.5,
                ..PostProcessSettings::default()
            },
        );
        let corner = 0usize;
        assert!(warm[corner] > warm[corner + 2]);

        let mut grad = vec![[0.05f32, 0.05, 0.05], [0.85, 0.85, 0.85]];
        let low_c = encode_rgba8_post(
            &grad,
            2,
            1,
            &PostProcessSettings {
                contrast: 0.6,
                ..PostProcessSettings::default()
            },
        );
        let high_c = encode_rgba8_post(
            &grad,
            2,
            1,
            &PostProcessSettings {
                contrast: 1.4,
                ..PostProcessSettings::default()
            },
        );
        let spread_lo = i32::from(low_c[4]) - i32::from(low_c[0]);
        let spread_hi = i32::from(high_c[4]) - i32::from(high_c[0]);
        assert!(spread_hi > spread_lo);
        grad.clear();
    }
}
