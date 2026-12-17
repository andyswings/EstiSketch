//! Ray generation synchronized with [`estisketch_3d_core::Camera3D`].
//!
//! Coordinates use centered **meters** in right-handed **Z-up** world space.

use estisketch_3d_core::{Camera3D, Ray};
use glam::{Mat4, Vec3, Vec4};

/// Primary ray generator matching the active OpenGL 3.3 viewport camera pixel-for-pixel.
#[derive(Clone, Debug)]
pub struct RtCamera {
    /// Target image width in **pixels** (`>= 1`).
    pub width: u32,
    /// Target image height in **pixels** (`>= 1`).
    pub height: u32,
    /// Aspect ratio (`width / height`).
    pub aspect: f32,
    /// Camera eye world coordinates in **meters**.
    pub eye_pos: Vec3,
    /// Fallback look-at target in **meters**.
    pub target: Vec3,
    inv_vp: Mat4,
}

impl RtCamera {
    /// Construct an [`RtCamera`] from `camera` for a `(width, height)` pixel framebuffer.
    pub fn new(camera: &Camera3D, width: u32, height: u32) -> Result<Self, String> {
        if width == 0 || height == 0 {
            return Err(format!(
                "Render dimensions must be positive (got {width}x{height})"
            ));
        }
        let aspect = (width as f32) / (height as f32);
        let vp = camera.proj_matrix(aspect) * camera.view_matrix();
        if vp.determinant().abs() <= 1e-12 {
            return Err("Camera view-projection matrix is singular".to_string());
        }
        Ok(Self {
            width,
            height,
            aspect,
            eye_pos: camera.eye_pos(),
            target: camera.target,
            inv_vp: vp.inverse(),
        })
    }

    /// Generate a world-space primary [`Ray`] through pixel `(px, py)` with subpixel offset
    /// `(jitter_u, jitter_v)` in `[0.0, 1.0]` (`(0.5, 0.5)` is pixel center).
    pub fn generate_ray(&self, px: u32, py: u32, jitter_u: f32, jitter_v: f32) -> Ray {
        let ndc_x = ((px as f32 + jitter_u) / (self.width as f32)) * 2.0 - 1.0;
        let ndc_y = 1.0 - ((py as f32 + jitter_v) / (self.height as f32)) * 2.0;

        let near_clip = self.inv_vp * Vec4::new(ndc_x, ndc_y, -1.0, 1.0);
        let far_clip = self.inv_vp * Vec4::new(ndc_x, ndc_y, 1.0, 1.0);
        let origin = if near_clip.w.abs() > 1e-6 {
            near_clip.truncate() / near_clip.w
        } else {
            self.eye_pos
        };
        let far = if far_clip.w.abs() > 1e-6 {
            far_clip.truncate() / far_clip.w
        } else {
            self.target
        };
        Ray::new(origin, far - origin).unwrap_or_else(|| {
            let fallback_dir = (self.target - self.eye_pos).normalize_or_zero();
            let dir = if fallback_dir.length_squared() > 1e-6 {
                fallback_dir
            } else {
                Vec3::Y
            };
            Ray::from_normalized(self.eye_pos, dir, 1e-4, f32::INFINITY)
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use estisketch_3d_core::{CameraMode, CameraPreset};

    #[test]
    fn zero_dimensions_return_error() {
        let cam = Camera3D::default();
        assert!(RtCamera::new(&cam, 0, 720).is_err());
        assert!(RtCamera::new(&cam, 1280, 0).is_err());
    }

    #[test]
    fn center_and_corner_rays_match_camera3d_screen_ray() {
        let mut cam = Camera3D::default();
        cam.set_preset(CameraPreset::Iso, [-6.0, -5.0, 0.0], [6.0, 5.0, 4.5]);
        let rt_cam = RtCamera::new(&cam, 1280, 720).unwrap();
        let aspect = 1280.0 / 720.0;

        for (px, py) in [(640, 360), (0, 0), (1279, 0), (0, 719), (1279, 719)] {
            let ndc_x = ((px as f32 + 0.5) / 1280.0) * 2.0 - 1.0;
            let ndc_y = 1.0 - ((py as f32 + 0.5) / 720.0) * 2.0;
            let (exp_o, exp_d) = cam.screen_ray(ndc_x, ndc_y, aspect);
            let got = rt_cam.generate_ray(px, py, 0.5, 0.5);
            assert!((got.origin - exp_o).length() < 1e-4);
            assert!(got.dir.dot(exp_d) > 0.99999);
        }

        cam.set_mode(CameraMode::Walkthrough);
        cam.jump_to_point(1.0, -2.0, 0.0);
        let walk_rt = RtCamera::new(&cam, 800, 600).unwrap();
        let (exp_o, exp_d) = cam.screen_ray(0.0, 0.0, 800.0 / 600.0);
        let got = walk_rt.generate_ray(400, 300, 0.5, 0.5);
        assert!((got.origin - exp_o).length() < 1e-4);
        assert!(got.dir.dot(exp_d) > 0.99999);
    }
}
