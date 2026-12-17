//! Preetham physical sun & sky dome linked to EstiSketch compass north and sun position.
//!
//! All directional vectors use right-handed **Z-up** world coordinates (`+Z` zenith).

use std::f32::consts::{FRAC_PI_2, PI};

use estisketch_3d_core::{sun_direction_from_compass, sun_direction_from_time};
use glam::Vec3;
use serde::{Deserialize, Serialize};

const SKY_RADIANCE_SCALE: f32 = 0.22;

/// Solar position specification synchronized with EstiSketch's viewport or compass controls.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub enum SunConfig {
    /// Local time-of-day (`hour` in `6.0..=20.0`) matching the OpenGL 3.3 viewport.
    TimeOfDay {
        /// Plan north offset in **degrees** clockwise from `+Y`.
        north_angle_deg: f64,
        /// Local solar hour (`6.0..=20.0`, default `13.5`).
        hour: f32,
    },
    /// Explicit compass azimuth and solar elevation in **degrees**.
    Angles {
        /// Plan north offset in **degrees** clockwise from `+Y`.
        north_angle_deg: f64,
        /// Compass bearing clockwise from North (`0°=N`, `90°=E`, `180°=S`, `270°=W`).
        azimuth_deg: f64,
        /// Elevation above horizon in **degrees** (`-89.9..=89.9`).
        elevation_deg: f64,
    },
}

impl Default for SunConfig {
    fn default() -> Self {
        Self::TimeOfDay {
            north_angle_deg: 0.0,
            hour: 13.5,
        }
    }
}

impl SunConfig {
    /// Compute the normalized Z-up unit vector pointing toward the sun.
    pub fn sun_direction(&self) -> Vec3 {
        match *self {
            Self::TimeOfDay {
                north_angle_deg,
                hour,
            } => sun_direction_from_time(north_angle_deg, hour),
            Self::Angles {
                north_angle_deg,
                azimuth_deg,
                elevation_deg,
            } => sun_direction_from_compass(north_angle_deg, azimuth_deg, elevation_deg),
        }
    }
}

/// Configuration parameters for [`PreethamSky`].
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct SkyConfig {
    /// Solar direction specification.
    pub sun: SunConfig,
    /// Atmospheric turbidity (`1.7..=10.0`, default `2.5` clear sky).
    pub turbidity: f32,
    /// Linear-light ground bounce albedo below the horizon.
    pub ground_albedo: [f32; 3],
    /// Solar disc half-angle in **degrees** (physical sun ≈ `0.266°`).
    pub sun_angular_radius_deg: f32,
}

impl Default for SkyConfig {
    fn default() -> Self {
        Self {
            sun: SunConfig::default(),
            turbidity: 2.5,
            ground_albedo: [0.18, 0.19, 0.16],
            sun_angular_radius_deg: 0.266,
        }
    }
}

#[derive(Copy, Clone, Debug)]
struct PerezCoeffs {
    a: f32,
    b: f32,
    c: f32,
    d: f32,
    e: f32,
}

impl PerezCoeffs {
    #[inline]
    fn eval(self, cos_theta: f32, gamma: f32) -> f32 {
        let cos_t = cos_theta.max(0.01);
        let cos_g = gamma.cos();
        (1.0 + self.a * (self.b / cos_t).exp())
            * (1.0 + self.c * (self.d * gamma).exp() + self.e * cos_g * cos_g)
    }
}

/// Preetham (1999) analytical sun & sky dome evaluator in linear Rec.709/sRGB radiance.
#[derive(Clone, Debug)]
pub struct PreethamSky {
    sun_dir: Vec3,
    sun_cos_radius: f32,
    ground_albedo: Vec3,
    horizon_fade: f32,
    sun_fade: f32,
    y_z: f32,
    x_z: f32,
    cy_z: f32,
    perez_y: PerezCoeffs,
    perez_x: PerezCoeffs,
    perez_cy: PerezCoeffs,
    norm_y: f32,
    norm_x: f32,
    norm_cy: f32,
}

impl PreethamSky {
    /// Precompute Preetham Perez coefficients and zenith chromaticities from `config`.
    pub fn new(config: &SkyConfig) -> Self {
        let raw_dir = config.sun.sun_direction();
        let sun_dir = if raw_dir.length_squared() > 1e-6 {
            raw_dir.normalize()
        } else {
            Vec3::Z
        };
        let t = config.turbidity.clamp(1.7, 10.0);
        let t2 = t * t;

        let sun_elev_rad = sun_dir.z.clamp(-1.0, 1.0).asin();
        let theta_s = (FRAC_PI_2 - sun_elev_rad).clamp(0.0, 89.5_f32.to_radians());
        let ts = theta_s;
        let ts2 = ts * ts;
        let ts3 = ts2 * ts;

        let chi = (4.0 / 9.0 - t / 120.0) * (PI - 2.0 * ts);
        let y_z = ((4.0453 * t - 4.9710) * chi.tan() - 0.2155 * t + 2.4192).max(0.1);

        let x_z = (0.00166 * ts3 - 0.00375 * ts2 + 0.00209 * ts) * t2
            + (-0.02903 * ts3 + 0.06377 * ts2 - 0.03202 * ts + 0.00394) * t
            + (0.11693 * ts3 - 0.21196 * ts2 + 0.06052 * ts + 0.25886);
        let cy_z = (0.00275 * ts3 - 0.00610 * ts2 + 0.00317 * ts) * t2
            + (-0.04214 * ts3 + 0.08970 * ts2 - 0.04153 * ts + 0.00516) * t
            + (0.15346 * ts3 - 0.26756 * ts2 + 0.06670 * ts + 0.26688);

        let perez_y = PerezCoeffs {
            a: 0.1787 * t - 1.4630,
            b: -0.3554 * t + 0.4275,
            c: -0.0227 * t + 5.3251,
            d: 0.1206 * t - 2.5771,
            e: -0.0670 * t + 0.3703,
        };
        let perez_x = PerezCoeffs {
            a: -0.0193 * t - 0.2592,
            b: -0.0665 * t + 0.0008,
            c: -0.0004 * t + 0.2125,
            d: -0.0641 * t - 0.8989,
            e: -0.0033 * t + 0.0452,
        };
        let perez_cy = PerezCoeffs {
            a: -0.0167 * t - 0.2608,
            b: -0.0950 * t + 0.0092,
            c: -0.0079 * t + 0.2102,
            d: -0.0441 * t - 1.6537,
            e: -0.0109 * t + 0.0529,
        };

        let norm_y = perez_y.eval(1.0, ts).abs().max(1e-5);
        let norm_x = perez_x.eval(1.0, ts).abs().max(1e-5);
        let norm_cy = perez_cy.eval(1.0, ts).abs().max(1e-5);

        let radius_rad = config.sun_angular_radius_deg.clamp(0.05, 5.0).to_radians();
        let horizon_fade = smoothstep(-0.08, 0.08, sun_dir.z);
        let sun_fade = smoothstep(0.0, 0.18, sun_dir.z);

        Self {
            sun_dir,
            sun_cos_radius: radius_rad.cos(),
            ground_albedo: Vec3::from_array(config.ground_albedo).clamp(Vec3::ZERO, Vec3::ONE),
            horizon_fade,
            sun_fade,
            y_z,
            x_z: x_z.clamp(0.15, 0.55),
            cy_z: cy_z.clamp(0.15, 0.55),
            perez_y,
            perez_x,
            perez_cy,
            norm_y,
            norm_x,
            norm_cy,
        }
    }

    /// Normalized Z-up unit direction toward the sun.
    #[inline]
    pub fn sun_direction(&self) -> Vec3 {
        self.sun_dir
    }

    /// Cosine of the solar disc half-angle for soft shadow cone sampling.
    #[inline]
    pub fn sun_cos_radius(&self) -> f32 {
        self.sun_cos_radius
    }

    /// Direct linear solar irradiance `[r, g, b]` (`Vec3::ZERO` when sun is at or below horizon).
    pub fn sun_irradiance(&self) -> Vec3 {
        if self.sun_dir.z <= 0.0 {
            return Vec3::ZERO;
        }
        let low_sun = 1.0 - smoothstep(0.0, 0.45, self.sun_dir.z);
        let midday = Vec3::new(12.0, 11.4, 10.2);
        let golden = Vec3::new(11.5, 7.6, 4.2);
        midday.lerp(golden, low_sun) * self.sun_fade
    }

    /// Sample analytical sky dome radiance (excluding the hard solar disc) along unit `dir`.
    pub fn sample_sky(&self, dir: Vec3) -> Vec3 {
        let d = if dir.length_squared() > 1e-6 {
            dir.normalize()
        } else {
            Vec3::Z
        };
        let sky_up = self.sample_upper_hemisphere(d.with_z(d.z.max(0.005)).normalize());
        if d.z >= 0.0 {
            return sky_up;
        }
        let horizon_col = self.sample_upper_hemisphere(Vec3::new(d.x, d.y, 0.01).normalize());
        let ground_lit = self.ground_albedo
            * (0.35 * horizon_col + Vec3::splat(0.03))
            * (0.15 + 0.85 * self.horizon_fade);
        let blend = smoothstep(-0.22, 0.0, d.z);
        ground_lit.lerp(horizon_col, blend)
    }

    /// Sample background radiance including the visible solar disc for primary/specular miss rays.
    pub fn evaluate_background(&self, dir: Vec3) -> Vec3 {
        let mut rad = self.sample_sky(dir);
        if self.sun_dir.z > 0.0 {
            let cos_angle = dir.normalize_or_zero().dot(self.sun_dir);
            if cos_angle >= self.sun_cos_radius {
                rad += self.sun_irradiance() * 64.0;
            }
        }
        rad
    }

    /// Estimate soft hemisphere fill radiance for v1.2.2 direct-only shading around `normal`.
    pub fn ambient_hemisphere(&self, normal: Vec3) -> Vec3 {
        let zenith = self.sample_sky(Vec3::Z);
        let horizon = self.sample_sky(Vec3::new(1.0, 0.0, 0.08).normalize());
        let sky_fill = horizon.lerp(zenith, 0.45);
        let ground_fill = self.ground_albedo * sky_fill * 0.65;
        let t = (normal.z * 0.5 + 0.5).clamp(0.0, 1.0);
        ground_fill.lerp(sky_fill, t)
    }

    fn sample_upper_hemisphere(&self, dir: Vec3) -> Vec3 {
        if self.horizon_fade <= 1e-4 {
            return Vec3::new(0.01, 0.015, 0.03);
        }
        let cos_theta = dir.z.clamp(0.01, 1.0);
        let gamma = dir.dot(self.sun_dir).clamp(-1.0, 1.0).acos();

        let lum =
            self.y_z * (self.perez_y.eval(cos_theta, gamma) / self.norm_y) * SKY_RADIANCE_SCALE;
        let x = (self.x_z * (self.perez_x.eval(cos_theta, gamma) / self.norm_x)).clamp(0.08, 0.70);
        let y =
            (self.cy_z * (self.perez_cy.eval(cos_theta, gamma) / self.norm_cy)).clamp(0.08, 0.70);

        let cie_y = lum.max(0.0);
        let cie_x = cie_y * (x / y);
        let cie_z = cie_y * ((1.0 - x - y).max(0.0) / y);

        let rgb = Vec3::new(
            3.2404542 * cie_x - 1.5371385 * cie_y - 0.4985314 * cie_z,
            -0.969_266 * cie_x + 1.8760108 * cie_y + 0.0415560 * cie_z,
            0.0556434 * cie_x - 0.2040259 * cie_y + 1.0572252 * cie_z,
        );
        sanitize_vec3(rgb) * self.horizon_fade
    }
}

#[inline]
fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[inline]
fn sanitize_vec3(v: Vec3) -> Vec3 {
    let fix = |c: f32| if c.is_finite() { c.max(0.0) } else { 0.0 };
    Vec3::new(fix(v.x), fix(v.y), fix(v.z))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sky_is_finite_non_negative_and_brighter_near_sun() {
        let cfg = SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 135.0,
                elevation_deg: 35.0,
            },
            ..SkyConfig::default()
        };
        let sky = PreethamSky::new(&cfg);
        let sun = sky.sun_direction();
        let toward_sun = (sun + Vec3::new(0.0, 0.0, 0.15)).normalize();
        let opposite = Vec3::new(-sun.x, -sun.y, sun.z.max(0.2)).normalize();

        let rad_sun = sky.sample_sky(toward_sun);
        let rad_opp = sky.sample_sky(opposite);
        assert!(rad_sun.is_finite() && rad_sun.min_element() >= 0.0);
        assert!(rad_opp.is_finite() && rad_opp.min_element() >= 0.0);
        assert!(rad_sun.length() > rad_opp.length());
        assert!(sky.sun_irradiance().length() > 1.0);
    }

    #[test]
    fn compass_north_rotation_shifts_sun_and_night_clamps_direct_sun() {
        let sky_n0 = PreethamSky::new(&SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 0.0,
                elevation_deg: 40.0,
            },
            ..SkyConfig::default()
        });
        let sky_n90 = PreethamSky::new(&SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 90.0,
                azimuth_deg: 0.0,
                elevation_deg: 40.0,
            },
            ..SkyConfig::default()
        });
        assert!(sky_n0.sun_direction().y > 0.5);
        assert!(sky_n90.sun_direction().x > 0.5);

        let night = PreethamSky::new(&SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 180.0,
                elevation_deg: -10.0,
            },
            ..SkyConfig::default()
        });
        assert_eq!(night.sun_irradiance(), Vec3::ZERO);
        let bg = night.evaluate_background(Vec3::Z);
        assert!(bg.is_finite() && bg.min_element() >= 0.0);
    }
}
