//! Orbit/Dollhouse and First-Person Walkthrough cameras plus sun-direction helpers.
//!
//! All coordinates and distances are in centered **meters** using right-handed **Z-up** world space.

use glam::{Mat4, Vec3, Vec4};
use serde::{Deserialize, Serialize};

/// Serializable snapshot of a [`Camera3D`] state (coordinates in **meters**, Z-up).
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct CameraState {
    /// Camera mode (`"orbit"` or `"walkthrough"`).
    pub mode: String,
    /// Orbit pivot target in **meters**.
    pub target: [f32; 3],
    /// Orbit azimuth in **radians**.
    pub yaw_rad: f32,
    /// Orbit elevation pitch in **radians**.
    pub pitch_rad: f32,
    /// Orbit distance in **meters**.
    pub distance_m: f32,
    /// Walkthrough eye world position in **meters**.
    pub walk_eye: [f32; 3],
    /// Walkthrough look azimuth in **radians**.
    pub walk_yaw_rad: f32,
    /// Walkthrough look pitch in **radians**.
    pub walk_pitch_rad: f32,
    /// Vertical field of view in **degrees**.
    pub fov_deg: f32,
    /// Enable architectural 2-point perspective (keeps vertical world edges strictly parallel).
    #[serde(default)]
    pub two_point_perspective: bool,
}

/// Navigation mode for the 3D viewport and ray-tracing camera.
#[derive(Copy, Clone, Debug, PartialEq, Eq)]
pub enum CameraMode {
    Orbit,
    Walkthrough,
}

/// Standard architectural viewing angle presets.
#[derive(Copy, Clone, Debug, PartialEq, Eq)]
pub enum CameraPreset {
    Iso,
    Top,
    Front,
    Back,
    Left,
    Right,
}

impl CameraPreset {
    /// Parse a UI preset string case-insensitively.
    pub fn parse(name: &str) -> Result<Self, String> {
        match name.trim().to_lowercase().as_str() {
            "iso" => Ok(Self::Iso),
            "top" => Ok(Self::Top),
            "front" => Ok(Self::Front),
            "back" => Ok(Self::Back),
            "left" => Ok(Self::Left),
            "right" => Ok(Self::Right),
            other => Err(format!("Unknown camera preset '{other}'")),
        }
    }
}

/// Interactive Z-up 3D camera supporting Orbit/Dollhouse and Walkthrough modes.
#[derive(Clone, Debug)]
pub struct Camera3D {
    /// Current navigation mode.
    pub mode: CameraMode,
    /// Orbit pivot target in **meters** (Z-up).
    pub target: Vec3,
    /// Orbit azimuth around `+Z` in **radians**.
    pub yaw_rad: f32,
    /// Orbit elevation angle above horizontal XY plane in **radians** (`+` = looking down).
    pub pitch_rad: f32,
    /// Distance from eye to orbit target in **meters**.
    pub distance_m: f32,
    /// First-person walkthrough eye world coordinates in **meters** (Z-up).
    pub walk_eye: Vec3,
    /// First-person look azimuth in **radians** (`0` looks along `+X`).
    pub walk_yaw_rad: f32,
    /// First-person look pitch in **radians** (`0` horizontal).
    pub walk_pitch_rad: f32,
    /// Vertical field of view in **degrees**.
    pub fov_deg: f32,
    /// Enable architectural 2-point perspective (keeps vertical world edges strictly parallel).
    pub two_point_perspective: bool,
}

impl Default for Camera3D {
    fn default() -> Self {
        Self {
            mode: CameraMode::Orbit,
            target: Vec3::new(0.0, 0.0, 1.2),
            yaw_rad: -0.95,
            pitch_rad: 0.48,
            distance_m: 16.0,
            walk_eye: Vec3::new(0.0, -4.0, 1.676),
            walk_yaw_rad: std::f32::consts::FRAC_PI_2,
            walk_pitch_rad: 0.0,
            fov_deg: 45.0,
            two_point_perspective: false,
        }
    }
}

impl Camera3D {
    /// Switch between Orbit and Walkthrough navigation modes smoothly.
    pub fn set_mode(&mut self, mode: CameraMode) {
        if self.mode == mode {
            return;
        }
        if mode == CameraMode::Walkthrough {
            let eye = self.eye_pos();
            let dir = (self.target - eye).normalize_or_zero();
            self.walk_eye = Vec3::new(eye.x, eye.y, 1.676);
            if dir.length_squared() > 1e-4 {
                self.walk_yaw_rad = dir.y.atan2(dir.x);
                self.walk_pitch_rad = dir.z.clamp(-0.6, 0.6).asin();
            }
        } else {
            let fwd = self.walk_forward();
            self.target = self.walk_eye + fwd * 4.0;
            let rel = -fwd;
            self.yaw_rad = rel.y.atan2(rel.x);
            self.pitch_rad = (-self.walk_pitch_rad).clamp(-1.4, 1.52);
            self.distance_m = self.distance_m.clamp(4.0, 30.0);
        }
        self.mode = mode;
    }

    fn walk_forward(&self) -> Vec3 {
        let (sp, cp) = self.walk_pitch_rad.sin_cos();
        let (sy, cy) = self.walk_yaw_rad.sin_cos();
        Vec3::new(cp * cy, cp * sy, sp).normalize_or_zero()
    }

    /// Return current camera eye world coordinates in **meters**.
    pub fn eye_pos(&self) -> Vec3 {
        match self.mode {
            CameraMode::Orbit => {
                let (sp, cp) = self.pitch_rad.sin_cos();
                let (sy, cy) = self.yaw_rad.sin_cos();
                self.target + Vec3::new(cp * cy, cp * sy, sp) * self.distance_m
            }
            CameraMode::Walkthrough => self.walk_eye,
        }
    }

    /// Return true when orbiting from a steep downward dollhouse perspective.
    pub fn is_looking_down(&self) -> bool {
        self.mode == CameraMode::Orbit && self.pitch_rad > 0.55
    }

    /// Compute `(horizontal_forward, tan_pitch)` when 2-point perspective is active and safe.
    fn effective_two_point_shift(&self) -> Option<(Vec3, f32)> {
        if !self.two_point_perspective {
            return None;
        }
        let dir = match self.mode {
            CameraMode::Orbit => (self.target - self.eye_pos()).normalize_or_zero(),
            CameraMode::Walkthrough => self.walk_forward(),
        };
        if dir.z.abs() >= 0.85 {
            return None;
        }
        let horiz = dir.x.hypot(dir.y);
        if horiz <= 1e-4 {
            return None;
        }
        let fwd_h = Vec3::new(dir.x / horiz, dir.y / horiz, 0.0);
        let tan_pitch = (dir.z / horiz).clamp(-1.5, 1.5);
        Some((fwd_h, tan_pitch))
    }

    /// Compute the Z-up right-handed view matrix.
    pub fn view_matrix(&self) -> Mat4 {
        let eye = self.eye_pos();
        if let Some((fwd_h, _)) = self.effective_two_point_shift() {
            return Mat4::look_at_rh(eye, eye + fwd_h, Vec3::Z);
        }
        match self.mode {
            CameraMode::Orbit => {
                let up = if self.pitch_rad.abs() > 1.48 {
                    let (sy, cy) = self.yaw_rad.sin_cos();
                    Vec3::new(-cy, -sy, 0.0)
                } else {
                    Vec3::Z
                };
                Mat4::look_at_rh(eye, self.target, up)
            }
            CameraMode::Walkthrough => {
                let fwd = self.walk_forward();
                Mat4::look_at_rh(eye, eye + fwd, Vec3::Z)
            }
        }
    }

    /// Compute the perspective projection matrix for OpenGL clip space (`-1..1`).
    pub fn proj_matrix(&self, aspect: f32) -> Mat4 {
        let mut proj =
            Mat4::perspective_rh_gl(self.fov_deg.to_radians(), aspect.max(0.05), 0.05, 500.0);
        if let Some((_, tan_pitch)) = self.effective_two_point_shift() {
            proj.z_axis.y = proj.y_axis.y * tan_pitch;
        }
        proj
    }

    /// Unproject OpenGL NDC coordinates `(ndc_x, ndc_y)` in `[-1, 1]` into `(origin_m, dir_m)`.
    pub fn screen_ray(&self, ndc_x: f32, ndc_y: f32, aspect: f32) -> (Vec3, Vec3) {
        let vp = self.proj_matrix(aspect) * self.view_matrix();
        let inv_vp = vp.inverse();
        let near_clip = inv_vp * Vec4::new(ndc_x, ndc_y, -1.0, 1.0);
        let far_clip = inv_vp * Vec4::new(ndc_x, ndc_y, 1.0, 1.0);
        let origin = if near_clip.w.abs() > 1e-6 {
            near_clip.truncate() / near_clip.w
        } else {
            self.eye_pos()
        };
        let far = if far_clip.w.abs() > 1e-6 {
            far_clip.truncate() / far_clip.w
        } else {
            self.target
        };
        let dir = (far - origin).normalize_or_zero();
        (origin, dir)
    }

    /// Rotate orbit camera (or walkthrough head) from mouse pixel delta `(dx, dy)`.
    pub fn orbit_drag(&mut self, dx: f32, dy: f32) {
        let sens = 0.0065;
        match self.mode {
            CameraMode::Orbit => {
                self.yaw_rad -= dx * sens;
                self.pitch_rad = (self.pitch_rad + dy * sens).clamp(-1.45, 1.54);
            }
            CameraMode::Walkthrough => {
                self.walk_yaw_rad -= dx * sens;
                self.walk_pitch_rad = (self.walk_pitch_rad - dy * sens).clamp(-1.35, 1.35);
            }
        }
    }

    /// Pan target parallel to ground/camera plane from mouse pixel delta `(dx, dy)`.
    pub fn pan_drag(&mut self, dx: f32, dy: f32) {
        let view = self.view_matrix();
        let right = Vec3::new(view.x_axis.x, view.y_axis.x, view.z_axis.x).normalize_or_zero();
        let cam_up = Vec3::new(view.x_axis.y, view.y_axis.y, view.z_axis.y).normalize_or_zero();
        let scale = match self.mode {
            CameraMode::Orbit => self.distance_m * 0.0016,
            CameraMode::Walkthrough => 0.015,
        };
        let shift = (-right * dx + cam_up * dy) * scale;
        match self.mode {
            CameraMode::Orbit => self.target += shift,
            CameraMode::Walkthrough => self.walk_eye += shift,
        }
    }

    /// Zoom toward target on scroll wheel delta (`+` zooms in).
    pub fn zoom_scroll(&mut self, delta: f32) {
        match self.mode {
            CameraMode::Orbit => {
                let factor = (1.0 - delta * 0.12).clamp(0.55, 1.45);
                self.distance_m = (self.distance_m * factor).clamp(0.6, 220.0);
            }
            CameraMode::Walkthrough => {
                let flat_fwd = Vec3::new(self.walk_yaw_rad.cos(), self.walk_yaw_rad.sin(), 0.0);
                self.walk_eye += flat_fwd * (delta * 0.6);
            }
        }
    }

    /// Translate eye/target incrementally in **meters** (used by keyboard `W/A/S/D/Q/E`).
    pub fn walk_move(&mut self, forward_m: f32, right_m: f32, up_m: f32) {
        match self.mode {
            CameraMode::Walkthrough => {
                let fwd = Vec3::new(self.walk_yaw_rad.cos(), self.walk_yaw_rad.sin(), 0.0);
                let right = Vec3::new(fwd.y, -fwd.x, 0.0);
                self.walk_eye += fwd * forward_m + right * right_m + Vec3::Z * up_m;
            }
            CameraMode::Orbit => {
                let yaw = self.yaw_rad + std::f32::consts::PI;
                let fwd = Vec3::new(yaw.cos(), yaw.sin(), 0.0);
                let right = Vec3::new(fwd.y, -fwd.x, 0.0);
                self.target += fwd * forward_m + right * right_m + Vec3::Z * up_m;
            }
        }
    }

    /// Frame the entire scene bounding box `[min, max]` in **meters**.
    pub fn fit_bounds(&mut self, min: [f32; 3], max: [f32; 3]) {
        let vmin = Vec3::from_array(min);
        let vmax = Vec3::from_array(max);
        let center = 0.5 * (vmin + vmax);
        let extent = (vmax - vmin).max(Vec3::splat(2.0));
        let radius = extent.length() * 0.5;
        self.mode = CameraMode::Orbit;
        self.target = center;
        self.distance_m =
            (radius / (0.5 * self.fov_deg.to_radians()).tan() * 1.15).clamp(3.0, 220.0);
    }

    /// Jump into first-person Walkthrough eye height (`1.676 m`) above a point.
    pub fn jump_to_point(&mut self, x_m: f32, y_m: f32, floor_z_m: f32) {
        self.mode = CameraMode::Walkthrough;
        self.walk_eye = Vec3::new(x_m, y_m, floor_z_m + 1.676);
        self.walk_pitch_rad = 0.0;
    }

    /// Serialize this camera into a validated, JSON-ready [`CameraState`].
    pub fn to_state(&self) -> CameraState {
        let mode = match self.mode {
            CameraMode::Orbit => "orbit",
            CameraMode::Walkthrough => "walkthrough",
        };
        CameraState {
            mode: mode.to_string(),
            target: self.target.to_array(),
            yaw_rad: self.yaw_rad,
            pitch_rad: self.pitch_rad,
            distance_m: self.distance_m,
            walk_eye: self.walk_eye.to_array(),
            walk_yaw_rad: self.walk_yaw_rad,
            walk_pitch_rad: self.walk_pitch_rad,
            fov_deg: self.fov_deg,
            two_point_perspective: self.two_point_perspective,
        }
    }

    /// Reconstruct a [`Camera3D`] from a serialized [`CameraState`], validating finiteness.
    pub fn from_state(state: &CameraState) -> Result<Self, String> {
        let mode = match state.mode.trim().to_lowercase().as_str() {
            "orbit" => CameraMode::Orbit,
            "walk" | "walkthrough" => CameraMode::Walkthrough,
            other => return Err(format!("Unknown camera mode '{other}'")),
        };
        let target = Vec3::from_array(state.target);
        let walk_eye = Vec3::from_array(state.walk_eye);
        if !target.is_finite()
            || !walk_eye.is_finite()
            || !state.yaw_rad.is_finite()
            || !state.pitch_rad.is_finite()
            || !state.distance_m.is_finite()
            || !state.walk_yaw_rad.is_finite()
            || !state.walk_pitch_rad.is_finite()
            || !state.fov_deg.is_finite()
        {
            return Err("CameraState fields must all be finite".to_string());
        }
        Ok(Self {
            mode,
            target,
            yaw_rad: state.yaw_rad,
            pitch_rad: state.pitch_rad.clamp(-1.45, 1.54),
            distance_m: state.distance_m.clamp(0.6, 220.0),
            walk_eye,
            walk_yaw_rad: state.walk_yaw_rad,
            walk_pitch_rad: state.walk_pitch_rad.clamp(-1.35, 1.35),
            fov_deg: state.fov_deg.clamp(15.0, 110.0),
            two_point_perspective: state.two_point_perspective,
        })
    }

    /// Apply a standard architectural viewing angle preset framed to scene bounds.
    pub fn set_preset(&mut self, preset: CameraPreset, min: [f32; 3], max: [f32; 3]) {
        self.fit_bounds(min, max);
        match preset {
            CameraPreset::Iso => {
                self.yaw_rad = -0.95;
                self.pitch_rad = 0.48;
            }
            CameraPreset::Top => {
                self.yaw_rad = -std::f32::consts::FRAC_PI_2;
                self.pitch_rad = 1.54;
            }
            CameraPreset::Front => {
                self.yaw_rad = -std::f32::consts::FRAC_PI_2;
                self.pitch_rad = 0.14;
            }
            CameraPreset::Back => {
                self.yaw_rad = std::f32::consts::FRAC_PI_2;
                self.pitch_rad = 0.14;
            }
            CameraPreset::Left => {
                self.yaw_rad = std::f32::consts::PI;
                self.pitch_rad = 0.14;
            }
            CameraPreset::Right => {
                self.yaw_rad = 0.0;
                self.pitch_rad = 0.14;
            }
        }
    }
}

/// Compute normalized Z-up unit direction toward the sun from plan north (`degrees`) and local
/// time of day (`5.0..=22.0` hours), allowing sunrise, golden hour, twilight, and night elevations.
pub fn sun_direction_from_time(north_angle_deg: f64, time_of_day_hour: f32) -> Vec3 {
    let h = time_of_day_hour.clamp(5.0, 22.0);
    // Midday peaks near 13:00; 05:00-06:15 and 19:45-22:00 dip below horizon for twilight/night.
    let solar_angle = (h - 13.0) / 6.8 * std::f32::consts::FRAC_PI_2;
    let elev = solar_angle.cos() * 1.18 - 0.08;
    let t = (h - 5.0) / 17.0;
    let az = (-north_angle_deg as f32).to_radians() + (-2.45 + t * 4.9);
    Vec3::new(elev.cos() * az.cos(), elev.cos() * az.sin(), elev.sin()).normalize_or_zero()
}

/// Compute normalized Z-up unit direction toward the sun from plan north (`degrees` clockwise from
/// `+Y`), compass azimuth (`degrees` clockwise from North: `0°=N`, `90°=E`, `180°=S`, `270°=W`),
/// and solar elevation above the horizon (`degrees`).
pub fn sun_direction_from_compass(
    north_angle_deg: f64,
    azimuth_deg: f64,
    elevation_deg: f64,
) -> Vec3 {
    let bearing_rad = (azimuth_deg + north_angle_deg).to_radians() as f32;
    let elev_rad = elevation_deg.clamp(-89.9, 89.9).to_radians() as f32;
    let (se, ce) = elev_rad.sin_cos();
    let (sb, cb) = bearing_rad.sin_cos();
    Vec3::new(ce * sb, ce * cb, se).normalize_or_zero()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn camera_presets_and_fit_stay_finite() {
        let mut cam = Camera3D::default();
        for preset in [
            CameraPreset::Iso,
            CameraPreset::Top,
            CameraPreset::Front,
            CameraPreset::Back,
            CameraPreset::Left,
            CameraPreset::Right,
        ] {
            cam.set_preset(preset, [-6.0, -5.0, 0.0], [6.0, 5.0, 4.5]);
            let v = cam.view_matrix();
            let p = cam.proj_matrix(16.0 / 9.0);
            assert!(v.is_finite());
            assert!(p.is_finite());
        }
        assert!(cam.distance_m >= 3.0);
    }

    #[test]
    fn walkthrough_jump_sets_eye_height() {
        let mut cam = Camera3D::default();
        cam.jump_to_point(1.5, -2.0, 2.7);
        assert_eq!(cam.mode, CameraMode::Walkthrough);
        assert!((cam.eye_pos().z - 4.376).abs() < 1e-4);
    }

    #[test]
    fn center_screen_ray_points_along_view_axis() {
        let mut cam = Camera3D::default();
        cam.fit_bounds([-4.0, -3.0, 0.0], [4.0, 3.0, 2.7]);
        let (origin, dir) = cam.screen_ray(0.0, 0.0, 16.0 / 9.0);
        let expected = (cam.target - cam.eye_pos()).normalize();
        assert!(dir.dot(expected) > 0.999);
        assert!((origin - cam.eye_pos()).length() < 0.2);

        cam.set_mode(CameraMode::Walkthrough);
        let (_, wdir) = cam.screen_ray(0.0, 0.0, 16.0 / 9.0);
        assert!(wdir.dot(cam.walk_forward()) > 0.999);
    }

    #[test]
    fn default_iso_camera_does_not_auto_hide_roofs() {
        let mut cam = Camera3D::default();
        assert!(!cam.is_looking_down());
        cam.set_preset(CameraPreset::Iso, [-6.0, -5.0, 0.0], [6.0, 5.0, 4.5]);
        assert!(!cam.is_looking_down());
        cam.set_preset(CameraPreset::Top, [-6.0, -5.0, 0.0], [6.0, 5.0, 4.5]);
        assert!(cam.is_looking_down());
    }

    #[test]
    fn sun_direction_helpers_respect_compass_and_time() {
        let north = sun_direction_from_compass(0.0, 0.0, 0.0);
        assert!((north - Vec3::Y).length() < 1e-5);
        let east = sun_direction_from_compass(0.0, 90.0, 0.0);
        assert!((east - Vec3::X).length() < 1e-5);
        let south = sun_direction_from_compass(0.0, 180.0, 0.0);
        assert!((south - Vec3::NEG_Y).length() < 1e-5);
        let rotated_north = sun_direction_from_compass(90.0, 0.0, 0.0);
        assert!((rotated_north - Vec3::X).length() < 1e-5);

        let noon = sun_direction_from_time(0.0, 13.0);
        assert!((noon.length() - 1.0).abs() < 1e-5);
        assert!(noon.z > 0.5);
    }

    #[test]
    fn camera_state_round_trip_and_validation() {
        let mut cam = Camera3D::default();
        cam.set_preset(CameraPreset::Front, [-4.0, -3.0, 0.0], [4.0, 3.0, 3.0]);
        let st = cam.to_state();
        let json = serde_json::to_string(&st).unwrap();
        let parsed: CameraState = serde_json::from_str(&json).unwrap();
        let restored = Camera3D::from_state(&parsed).unwrap();
        assert_eq!(restored.mode, CameraMode::Orbit);
        assert!((restored.yaw_rad - cam.yaw_rad).abs() < 1e-5);
        assert!((restored.distance_m - cam.distance_m).abs() < 1e-5);

        cam.jump_to_point(1.2, -2.5, 0.0);
        cam.walk_yaw_rad = 0.75;
        let walk_st = cam.to_state();
        let walk_restored = Camera3D::from_state(&walk_st).unwrap();
        assert_eq!(walk_restored.mode, CameraMode::Walkthrough);
        assert!((walk_restored.walk_eye - cam.walk_eye).length() < 1e-5);
        assert!((walk_restored.walk_yaw_rad - 0.75).abs() < 1e-5);

        let mut bad = walk_st.clone();
        bad.mode = "orthographic_invalid".to_string();
        assert!(Camera3D::from_state(&bad).is_err());

        let mut nan_st = walk_st;
        nan_st.distance_m = f32::NAN;
        assert!(Camera3D::from_state(&nan_st).is_err());

        // Legacy JSON without two_point_perspective defaults to false
        let legacy_json = json.replace(",\"two_point_perspective\":false", "");
        let legacy_parsed: CameraState = serde_json::from_str(&legacy_json).unwrap();
        assert!(!legacy_parsed.two_point_perspective);
    }

    #[test]
    fn two_point_perspective_keeps_verticals_parallel_and_target_centered() {
        let mut cam = Camera3D::default();
        cam.set_preset(CameraPreset::Iso, [-6.0, -5.0, 0.0], [6.0, 5.0, 4.5]);
        cam.two_point_perspective = true;
        let vp = cam.proj_matrix(16.0 / 9.0) * cam.view_matrix();

        let p_bot = vp * Vec4::new(3.0, 2.0, 0.0, 1.0);
        let p_top = vp * Vec4::new(3.0, 2.0, 3.0, 1.0);
        let ndc_x_bot = p_bot.x / p_bot.w;
        let ndc_x_top = p_top.x / p_top.w;
        assert!(
            (ndc_x_bot - ndc_x_top).abs() < 1e-4,
            "Vertical edge leaned: {ndc_x_bot} vs {ndc_x_top}"
        );

        let tgt = vp * cam.target.extend(1.0);
        let tgt_ndc_y = tgt.y / tgt.w;
        assert!(
            tgt_ndc_y.abs() < 1e-3,
            "Look target shifted vertically: {tgt_ndc_y}"
        );

        // Evening/night hours dip below horizon cleanly
        assert!(sun_direction_from_time(0.0, 5.0).z < 0.0);
        assert!(sun_direction_from_time(0.0, 21.5).z < 0.0);
    }
}
