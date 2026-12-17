//! CPU texture storage, UV transform parity with GL shaders, and bilinear sRGB-to-linear sampling.

use std::collections::HashMap;

use estisketch_3d_core::mesh::srgb_to_linear;

/// Tightly packed RGBA8 sRGB image texture stored in CPU memory for path-traced sampling.
#[derive(Clone, Debug)]
pub struct CpuTexture {
    width: u32,
    height: u32,
    rgba_srgb: Vec<u8>,
}

impl CpuTexture {
    /// Construct a [`CpuTexture`] from tightly packed top-to-bottom RGBA8 sRGB bytes.
    pub fn from_rgba8(width: u32, height: u32, rgba_srgb: Vec<u8>) -> Result<Self, String> {
        let expected = (width as usize)
            .checked_mul(height as usize)
            .and_then(|px| px.checked_mul(4))
            .ok_or_else(|| "Texture dimensions overflow".to_string())?;
        if width == 0 || height == 0 || rgba_srgb.len() != expected {
            return Err(format!(
                "Invalid RGBA8 texture dimensions {width}x{height} (len={})",
                rgba_srgb.len()
            ));
        }
        Ok(Self {
            width,
            height,
            rgba_srgb,
        })
    }

    /// Texture width in **pixels**.
    pub fn width(&self) -> u32 {
        self.width
    }

    /// Texture height in **pixels**.
    pub fn height(&self) -> u32 {
        self.height
    }

    /// Bilinearly sample linear-light `[r, g, b, alpha]` (applying sRGB-to-linear on RGB)
    /// using `REPEAT` wrap coordinates.
    pub fn sample_linear(&self, u: f32, v: f32) -> [f32; 4] {
        self.sample_bilinear(u, v, |x, y| self.texel_linear(x, y))
    }

    /// Bilinearly sample raw normalized `[r, g, b, alpha]` in `0.0..=1.0` without sRGB
    /// gamma decoding (for tangent-space normal and linear roughness maps).
    pub fn sample_raw_linear(&self, u: f32, v: f32) -> [f32; 4] {
        self.sample_bilinear(u, v, |x, y| self.texel_raw(x, y))
    }

    fn sample_bilinear<F>(&self, u: f32, v: f32, fetch: F) -> [f32; 4]
    where
        F: Fn(u32, u32) -> [f32; 4],
    {
        let u_wrap = u.rem_euclid(1.0);
        let v_wrap = v.rem_euclid(1.0);
        let fx = u_wrap * (self.width as f32) - 0.5;
        let fy = v_wrap * (self.height as f32) - 0.5;

        let x0_i = fx.floor() as i64;
        let y0_i = fy.floor() as i64;
        let tx = fx - (x0_i as f32);
        let ty = fy - (y0_i as f32);

        let w = self.width as i64;
        let h = self.height as i64;
        let x0 = x0_i.rem_euclid(w) as u32;
        let x1 = (x0_i + 1).rem_euclid(w) as u32;
        let y0 = y0_i.rem_euclid(h) as u32;
        let y1 = (y0_i + 1).rem_euclid(h) as u32;

        let c00 = fetch(x0, y0);
        let c10 = fetch(x1, y0);
        let c01 = fetch(x0, y1);
        let c11 = fetch(x1, y1);

        let mut out = [0.0f32; 4];
        for i in 0..4 {
            let top = c00[i] * (1.0 - tx) + c10[i] * tx;
            let bot = c01[i] * (1.0 - tx) + c11[i] * tx;
            out[i] = top * (1.0 - ty) + bot * ty;
        }
        out
    }

    #[inline]
    fn texel_raw(&self, x: u32, y: u32) -> [f32; 4] {
        let idx = ((y as usize) * (self.width as usize) + (x as usize)) * 4;
        [
            self.rgba_srgb[idx] as f32 / 255.0,
            self.rgba_srgb[idx + 1] as f32 / 255.0,
            self.rgba_srgb[idx + 2] as f32 / 255.0,
            self.rgba_srgb[idx + 3] as f32 / 255.0,
        ]
    }

    #[inline]
    fn texel_linear(&self, x: u32, y: u32) -> [f32; 4] {
        let idx = ((y as usize) * (self.width as usize) + (x as usize)) * 4;
        [
            srgb_to_linear(self.rgba_srgb[idx] as f32 / 255.0),
            srgb_to_linear(self.rgba_srgb[idx + 1] as f32 / 255.0),
            srgb_to_linear(self.rgba_srgb[idx + 2] as f32 / 255.0),
            self.rgba_srgb[idx + 3] as f32 / 255.0,
        ]
    }
}

/// CPU registry of RGBA8 textures keyed by [`estisketch_3d_core::MaterialDef::albedo_texture`].
#[derive(Clone, Debug, Default)]
pub struct TextureLibrary {
    textures: HashMap<String, CpuTexture>,
}

impl TextureLibrary {
    /// Create an empty [`TextureLibrary`].
    pub fn new() -> Self {
        Self::default()
    }

    /// Insert or replace an RGBA8 texture under `tex_id`.
    pub fn insert_rgba8(
        &mut self,
        tex_id: impl Into<String>,
        width: u32,
        height: u32,
        rgba: Vec<u8>,
    ) -> Result<(), String> {
        let tex = CpuTexture::from_rgba8(width, height, rgba)?;
        self.textures.insert(tex_id.into(), tex);
        Ok(())
    }

    /// Look up a registered [`CpuTexture`] by identifier.
    pub fn get(&self, tex_id: &str) -> Option<&CpuTexture> {
        self.textures.get(tex_id)
    }

    /// Number of registered textures.
    pub fn len(&self) -> usize {
        self.textures.len()
    }

    /// Return `true` when no textures are registered.
    pub fn is_empty(&self) -> bool {
        self.textures.is_empty()
    }
}

/// Transform mesh `(u, v)` coordinates by `rotation_deg` (**degrees**) and `scale`
/// (`>= 0.1`), matching `estisketch_3d_gl`'s `rotate2d(uv, deg) / max(scale, 0.1)`.
#[inline]
pub fn transform_uv(uv: [f32; 2], scale: f32, rotation_deg: f32) -> [f32; 2] {
    let rad = rotation_deg.to_radians();
    let (s, c) = rad.sin_cos();
    let denom = scale.max(0.1);
    let rx = (c * uv[0] - s * uv[1]) / denom;
    let ry = (s * uv[0] + c * uv[1]) / denom;
    [rx, ry]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cpu_texture_validates_bounds_wraps_and_linearizes() {
        assert!(CpuTexture::from_rgba8(0, 2, vec![]).is_err());
        assert!(CpuTexture::from_rgba8(2, 2, vec![0; 12]).is_err());

        // 2x1: left pixel mid-grey sRGB 128, right pixel pure red
        let tex = CpuTexture::from_rgba8(2, 1, vec![128, 128, 128, 255, 255, 0, 0, 128]).unwrap();
        let c_left = tex.sample_linear(0.25, 0.5);
        assert!((c_left[0] - srgb_to_linear(128.0 / 255.0)).abs() < 1e-4);
        assert!((c_left[3] - 1.0).abs() < 1e-4);

        // Wrap around REPEAT boundary (u = 1.75 == 0.75)
        let c_right = tex.sample_linear(1.75, -0.5);
        assert!((c_right[0] - 1.0).abs() < 1e-4);
        assert!(c_right[1] < 1e-4);
        assert!((c_right[3] - 128.0 / 255.0).abs() < 1e-4);

        // Raw linear sampling must NOT apply sRGB gamma decoding
        let raw_left = tex.sample_raw_linear(0.25, 0.5);
        assert!((raw_left[0] - 128.0 / 255.0).abs() < 1e-4);
        assert!((raw_left[1] - 128.0 / 255.0).abs() < 1e-4);
        assert!((raw_left[3] - 1.0).abs() < 1e-4);
    }

    #[test]
    fn transform_uv_matches_gl_rotation_and_scale() {
        let out = transform_uv([1.0, 0.0], 2.0, 90.0);
        assert!(out[0].abs() < 1e-5);
        assert!((out[1] - 0.5).abs() < 1e-5);
    }
}
