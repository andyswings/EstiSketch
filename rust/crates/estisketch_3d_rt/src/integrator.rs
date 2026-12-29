//! Multi-core tiled CPU path tracer (`rayon`) with global illumination, window light portals,
//! and filmic tone mapping.
//!
//! Coordinates and distances use centered **meters** in right-handed **Z-up** world space.

use std::num::NonZeroUsize;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Instant;

use estisketch_3d_core::bvh::interpolate_scene_hit;
use estisketch_3d_core::mesh::srgb_to_linear;
use estisketch_3d_core::{
    is_part_visible, BuiltSceneMesh, Camera3D, MaterialStyle, PickFilter, Ray, SceneBvh,
    ScenePartMeta,
};
use glam::{Vec2, Vec3};
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::bsdf::{
    dielectric_f0, evaluate_cook_torrance, fresnel_schlick, glass_shadow_transmittance_per_face,
    pdf_cook_torrance, sample_cook_torrance,
};
use crate::camera::RtCamera;
use crate::lights::EmissiveLightSet;
use crate::portals::PortalSet;
use crate::procedural::{evaluate_ground_macro_modulation, evaluate_procedural_srgb};
use crate::rng::Rng;
use crate::sky::{PreethamSky, SkyConfig};
use crate::textures::{transform_uv, TextureLibrary};
use crate::tonemap::{encode_rgba8, ToneMapper};

const RAY_ORIGIN_OFFSET_M: f32 = 1e-4;

/// Compiled ray-tracing scene pairing [`BuiltSceneMesh`], [`SceneBvh`], textures, and lights.
pub struct RtScene {
    /// Compiled triangle meshes and materials.
    pub mesh: BuiltSceneMesh,
    /// Two-level SAH acceleration structure.
    pub bvh: SceneBvh,
    /// Registered RGBA8 textures referenced by material `albedo_texture` keys.
    pub textures: TextureLibrary,
    /// Power-weighted emissive triangle light set.
    pub lights: EmissiveLightSet,
    /// Exterior window and glazed door light portals for interior GI NEE.
    pub portals: PortalSet,
    /// Visibility filter matching Dollhouse level and Auto-Hide Roofs state.
    pub filter: PickFilter,
    /// World Z elevation of the virtual shadow-receiving ground plane in **meters**.
    pub ground_z_m: f32,
}

impl RtScene {
    /// Build an [`RtScene`] from compiled mesh parts, CPU textures, and a visibility filter.
    pub fn new(mesh: BuiltSceneMesh, textures: TextureLibrary, filter: PickFilter) -> Self {
        let bvh = SceneBvh::from_mesh(&mesh);
        let lights = EmissiveLightSet::from_mesh(&mesh, &filter);
        let portals = PortalSet::from_mesh(&mesh, &filter);
        let ground_z_m = bvh.bounds().map_or(0.0, |b| b.min.z) - 0.002;
        Self {
            mesh,
            bvh,
            textures,
            lights,
            portals,
            filter,
            ground_z_m,
        }
    }

    /// Return `true` when `meta` is visible under [`Self::filter`].
    #[inline]
    pub fn is_visible(&self, meta: &ScenePartMeta) -> bool {
        is_part_visible(
            &meta.level_id,
            meta.is_roof_or_ceiling,
            meta.z_min_m,
            meta.z_max_m,
            &self.filter,
        )
    }
}

fn default_interior_light_boost() -> f32 {
    1.0
}

/// Configuration for [`render_image`] and [`render_image_cancellable`].
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct RenderConfig {
    /// Output width in **pixels** (`>= 1`).
    pub width: u32,
    /// Output height in **pixels** (`>= 1`).
    pub height: u32,
    /// Samples per pixel (`>= 1`).
    pub samples: u32,
    /// Maximum indirect GI path bounces (`1` = direct only, default `4`).
    pub max_bounces: u32,
    /// Square tile edge length in **pixels** (`>= 1`, default `32`).
    pub tile_size: u32,
    /// Number of emissive light NEE samples per shading point (`default 1`).
    pub light_samples: u32,
    /// Number of exterior window portal NEE samples per shading point (`default 1`).
    pub portal_samples: u32,
    /// Maximum architectural glass layers traversed along a single primary/shadow path.
    pub max_glass_depth: u32,
    /// Tone mapping curve applied when encoding HDR pixels to sRGB RGBA8.
    pub tone_mapper: ToneMapper,
    /// Photographic exposure compensation in stops (`EV`, default `0.0`).
    pub exposure_ev: f32,
    /// Optional sky hemisphere ambient fill multiplier (`default 0.0`, GI supplies indirect fill).
    pub sky_ambient_strength: f32,
    /// Per-sample HDR luminance clamp (`<= 0.0` disables clamping, default `30.0`).
    pub firefly_clamp: f32,
    /// Render an infinite shadow-receiving ground plane at `scene.ground_z_m` (`default true`).
    pub ground_plane: bool,
    /// Multiplier for interior emissive light fixtures (`default 1.0`, auto-boosted at dusk/night).
    #[serde(default = "default_interior_light_boost")]
    pub interior_light_boost: f32,
    /// Optional maximum worker threads (`None` or `Some(0)` uses gentle auto allocation
    /// reserving 1–2 cores for the UI thread).
    #[serde(default)]
    pub max_threads: Option<usize>,
    /// Deterministic PRNG seed.
    pub seed: u64,
    /// Physical sun & sky dome configuration.
    pub sky: SkyConfig,
}

impl Default for RenderConfig {
    fn default() -> Self {
        Self {
            width: 1280,
            height: 720,
            samples: 32,
            max_bounces: 4,
            tile_size: 32,
            light_samples: 2,
            portal_samples: 1,
            max_glass_depth: 8,
            tone_mapper: ToneMapper::AcesFilmic,
            exposure_ev: 0.0,
            sky_ambient_strength: 0.0,
            firefly_clamp: 30.0,
            ground_plane: true,
            interior_light_boost: 1.0,
            max_threads: None,
            seed: 0,
            sky: SkyConfig::default(),
        }
    }
}

/// Detect the number of logical CPU threads available on this host (`>= 1`).
pub fn detected_cpu_threads() -> usize {
    std::thread::available_parallelism()
        .map(NonZeroUsize::get)
        .unwrap_or(1)
}

/// Compute the gentle default worker thread count reserving 1–2 cores for the GTK 4 UI thread.
pub fn default_gentle_thread_count(available_cores: usize) -> usize {
    let avail = available_cores.max(1);
    if avail <= 2 {
        1
    } else if avail <= 4 {
        avail - 1
    } else {
        avail - 2
    }
}

/// Resolve an optional user thread cap against `available_cores` (`None`/`Some(0)` = gentle auto).
pub fn resolve_render_thread_count(max_threads: Option<usize>, available_cores: usize) -> usize {
    let avail = available_cores.max(1);
    match max_threads {
        None | Some(0) => default_gentle_thread_count(avail),
        Some(cap) => cap.clamp(1, avail),
    }
}

/// Construct a scoped `rayon::ThreadPool` dedicated to one ray-tracing render.
pub(crate) fn build_render_thread_pool(thread_count: usize) -> Result<rayon::ThreadPool, String> {
    rayon::ThreadPoolBuilder::new()
        .num_threads(thread_count.max(1))
        .thread_name(|idx| format!("estisketch-rt-{idx}"))
        .build()
        .map_err(|e| format!("Failed to build ray-trace thread pool: {e}"))
}

/// Completed or cancelled render framebuffer in linear HDR, AOVs, and sRGB RGBA8.
#[derive(Clone, Debug)]
pub struct RenderOutput {
    /// Image width in **pixels**.
    pub width: u32,
    /// Image height in **pixels**.
    pub height: u32,
    /// Requested samples per pixel.
    pub samples: u32,
    /// Effective worker thread count used to render this frame.
    pub effective_threads: usize,
    /// Linear-light RGB framebuffer (`width * height` entries, top-to-bottom).
    pub hdr_rgb: Vec<[f32; 3]>,
    /// Auxiliary first-hit linear diffuse albedo buffer (`[0, 0, 0]` on sky pixels).
    pub aov_albedo: Vec<[f32; 3]>,
    /// Auxiliary first-hit unit world-space normal buffer (`[0, 0, 0]` on sky pixels).
    pub aov_normal: Vec<[f32; 3]>,
    /// Tone-mapped sRGB RGBA8 bytes (`width * height * 4` bytes, top-to-bottom).
    pub rgba8: Vec<u8>,
    /// Wall-clock render duration in **milliseconds**.
    pub elapsed_ms: f64,
    /// True if interrupted early by the cancellation flag.
    pub cancelled: bool,
}

/// Trace a shadow ray from `origin` along unit `dir` up to `max_dist` **meters** and return
/// linear RGB shadow transmittance (`Vec3::ZERO` if blocked by opaque geometry).
pub fn trace_shadow_transmittance(
    scene: &RtScene,
    origin: Vec3,
    dir: Vec3,
    max_dist: f32,
    ignore_tri: Option<(usize, u32)>,
) -> Vec3 {
    if max_dist <= RAY_ORIGIN_OFFSET_M {
        return Vec3::ONE;
    }
    let Some(ray) = Ray::with_bounds(origin, dir, RAY_ORIGIN_OFFSET_M, max_dist) else {
        return Vec3::ZERO;
    };
    let mut transmittance = Vec3::ONE;
    let blocked = scene.bvh.any_hit_filtered(
        &ray,
        |meta| scene.is_visible(meta),
        |hit| {
            if let Some((ign_part, ign_tri)) = ignore_tri {
                if hit.part_index == ign_part && hit.hit.tri_index == ign_tri {
                    return false;
                }
            }
            let Some(part) = scene.mesh.parts().get(hit.part_index) else {
                return true;
            };
            let mat = part.material();
            let pbr = mat.pbr_params();
            if pbr.is_glass || (pbr.transparent && pbr.alpha < 0.95) {
                let effective_t = if pbr.transmission > 0.05 {
                    pbr.transmission
                } else {
                    (1.0 - pbr.alpha).clamp(0.4, 0.95)
                };
                let atten = glass_shadow_transmittance_per_face(
                    Vec3::from_array(pbr.base_color_linear),
                    effective_t,
                    pbr.ior,
                    hit.hit.geom_normal.dot(ray.dir).abs(),
                );
                transmittance *= atten;
                transmittance.max_element() < 1e-3
            } else {
                true
            }
        },
    );
    if blocked {
        Vec3::ZERO
    } else {
        transmittance
    }
}

#[inline]
fn shade_ground_hit(scene: &RtScene, wp: Vec3) -> (Vec3, Vec3, f32) {
    let uv1 = [wp.x * 0.5, wp.y * 0.5];
    let (sin37, cos37) = 37.0f32.to_radians().sin_cos();
    let uv2 = [
        (cos37 * wp.x - sin37 * wp.y) / 6.2 + 0.41,
        (sin37 * wp.x + cos37 * wp.y) / 6.2 + 0.73,
    ];
    let macro_tint = evaluate_ground_macro_modulation(Vec2::new(wp.x, wp.y));

    let albedo = if let Some(tex) = scene.textures.get("builtin/grass/albedo") {
        let s1 = tex.sample_linear(uv1[0], uv1[1]);
        let s2 = tex.sample_linear(uv2[0], uv2[1]);
        let blended = Vec3::new(s1[0], s1[1], s1[2]) * 0.62 + Vec3::new(s2[0], s2[1], s2[2]) * 0.38;
        (blended * macro_tint).clamp(Vec3::ZERO, Vec3::ONE)
    } else {
        let (proc_srgb, _) = evaluate_procedural_srgb(
            Vec3::new(0.31, 0.43, 0.22),
            MaterialStyle::Grass,
            [wp.x, wp.y],
            wp,
            Vec3::Z,
            2.0,
            0.0,
        );
        Vec3::new(
            srgb_to_linear(proc_srgb.x),
            srgb_to_linear(proc_srgb.y),
            srgb_to_linear(proc_srgb.z),
        )
    };

    let roughness = if let Some(rtex) = scene.textures.get("builtin/grass/roughness") {
        let r1 = rtex.sample_raw_linear(uv1[0], uv1[1])[0];
        let r2 = rtex.sample_raw_linear(uv2[0], uv2[1])[0];
        (r1 * 0.62 + r2 * 0.38).clamp(0.70, 0.98)
    } else {
        0.90
    };

    let shading_n = if let Some(ntex) = scene.textures.get("builtin/grass/normal") {
        let raw = ntex.sample_raw_linear(uv1[0], uv1[1]);
        let mx = raw[0] * 2.0 - 1.0;
        let my = -(raw[1] * 2.0 - 1.0);
        let mz = raw[2] * 2.0 - 1.0;
        let perturbed = Vec3::new(mx * 0.45, my * 0.45, mz.max(0.35)).normalize_or_zero();
        if perturbed.z > 0.1 {
            perturbed
        } else {
            Vec3::Z
        }
    } else {
        Vec3::Z
    };

    (shading_n, albedo, roughness)
}

#[inline]
fn power_heuristic(pdf_a: f32, pdf_b: f32) -> f32 {
    let a2 = pdf_a * pdf_a;
    let b2 = pdf_b * pdf_b;
    let denom = a2 + b2;
    if denom > 1e-12 {
        a2 / denom
    } else {
        0.0
    }
}

/// Radiance and first-hit auxiliary AOVs returned by [`trace_path_with_aov`].
#[derive(Copy, Clone, Debug, Default)]
pub struct PathSample {
    /// Linear HDR path radiance contribution.
    pub radiance: Vec3,
    /// First non-glass hit diffuse linear albedo (`Vec3::ZERO` on sky miss).
    pub albedo: Vec3,
    /// First non-glass hit unit world-space shading normal (`Vec3::ZERO` on sky miss).
    pub normal: Vec3,
}

/// Evaluate one full multi-bounce global-illumination path with Cook-Torrance BSDF importance
/// sampling, Russian roulette, emissive NEE, and MIS-weighted window portal NEE.
pub fn trace_path(
    scene: &RtScene,
    sky: &PreethamSky,
    config: &RenderConfig,
    primary_ray: &Ray,
    rng: &mut Rng,
) -> Vec3 {
    trace_path_with_aov(scene, sky, config, primary_ray, rng).radiance
}

/// Evaluate one path and record first non-glass hit diffuse Albedo and World Normal AOVs.
pub fn trace_path_with_aov(
    scene: &RtScene,
    sky: &PreethamSky,
    config: &RenderConfig,
    primary_ray: &Ray,
    rng: &mut Rng,
) -> PathSample {
    let mut ray = *primary_ray;
    let mut throughput = Vec3::ONE;
    let mut accum = Vec3::ZERO;
    let mut aov_albedo = Vec3::ZERO;
    let mut aov_normal = Vec3::ZERO;
    let mut recorded_aov = false;
    let mut bounce = 0u32;
    let mut glass_depth = 0u32;
    let mut last_bsdf_pdf = 0.0f32;
    let mut last_was_specular = true;
    let max_bounces = config.max_bounces.max(1);

    loop {
        let bvh_hit = scene
            .bvh
            .intersect_ray_filtered(&ray, |meta| scene.is_visible(meta));
        let ground_t = if config.ground_plane && ray.dir.z < -1e-4 {
            let t = (scene.ground_z_m - ray.origin.z) / ray.dir.z;
            if t > ray.t_min && t < 200.0 && bvh_hit.as_ref().is_none_or(|h| t < h.hit.t) {
                Some(t)
            } else {
                None
            }
        } else {
            None
        };

        let (
            world_pos,
            geom_n,
            shading_n,
            albedo,
            roughness,
            metallic,
            ior,
            is_ground,
            self_emission,
            hit_part_tri,
        ) = if let Some(tg) = ground_t {
            let wp = ray.at(tg);
            if last_was_specular && bounce == 0 {
                let dist_xy = Vec2::new(wp.x - ray.origin.x, wp.y - ray.origin.y).length();
                let fade = (-dist_xy * 0.018).exp();
                accum += throughput * (1.0 - fade) * sky.sample_sky(ray.dir);
                throughput *= fade;
                if throughput.max_element() < 1e-4 {
                    break;
                }
            }
            let (ground_n, ground_albedo, ground_rough) = shade_ground_hit(scene, wp);
            (
                wp,
                Vec3::Z,
                ground_n,
                ground_albedo,
                ground_rough,
                0.0,
                1.5,
                true,
                None,
                None,
            )
        } else {
            let Some(hit) = bvh_hit else {
                if last_was_specular {
                    accum += throughput * sky.evaluate_background(ray.dir);
                } else {
                    let pdf_portal = if config.portal_samples > 0 {
                        scene.portals.pdf_solid_angle(ray.origin, ray.dir)
                    } else {
                        0.0
                    };
                    let w_mis = if pdf_portal > 0.0 {
                        power_heuristic(last_bsdf_pdf, pdf_portal)
                    } else {
                        1.0
                    };
                    accum += throughput * sky.sample_sky(ray.dir) * w_mis;
                }
                break;
            };

            let Some(part) = scene.mesh.parts().get(hit.part_index) else {
                break;
            };
            let interp = interpolate_scene_hit(&scene.mesh, &hit);
            let world_pos = interp.map_or_else(|| ray.at(hit.hit.t), |i| i.world_pos);
            let mut geom_n = hit.hit.geom_normal;
            if geom_n.dot(ray.dir) > 0.0 {
                geom_n = -geom_n;
            }
            let mut shading_n = interp.map_or(geom_n, |i| i.shading_normal);
            if shading_n.dot(ray.dir) > 0.0 {
                shading_n = -shading_n;
            }
            let uv = interp.map_or([0.0, 0.0], |i| i.uv);

            let mat = part.material();
            let pbr = mat.pbr_params();
            let tuv = transform_uv(uv, pbr.pattern_scale, pbr.pattern_rotation_deg);
            let mut rough_mod = 0.0f32;
            let mut albedo = Vec3::from_array(pbr.base_color_linear);
            if let Some(tex) = pbr.albedo_texture.and_then(|id| scene.textures.get(id)) {
                let sampled = tex.sample_linear(tuv[0], tuv[1]);
                let sampled_rgb = Vec3::new(sampled[0], sampled[1], sampled[2]);
                if pbr.albedo_texture_is_tinted {
                    albedo *= sampled_rgb;
                } else {
                    albedo = sampled_rgb;
                }
            } else {
                let base_srgb = Vec3::new(mat.base_color[0], mat.base_color[1], mat.base_color[2]);
                let (proc_srgb, rmod) = evaluate_procedural_srgb(
                    base_srgb,
                    pbr.style,
                    uv,
                    world_pos,
                    shading_n,
                    pbr.pattern_scale,
                    pbr.pattern_rotation_deg,
                );
                rough_mod = rmod;
                albedo = Vec3::new(
                    srgb_to_linear(proc_srgb.x),
                    srgb_to_linear(proc_srgb.y),
                    srgb_to_linear(proc_srgb.z),
                );
            }
            let roughness =
                if let Some(rtex) = pbr.roughness_texture.and_then(|id| scene.textures.get(id)) {
                    rtex.sample_raw_linear(tuv[0], tuv[1])[0].clamp(0.06, 0.98)
                } else {
                    (pbr.roughness + rough_mod).clamp(0.06, 0.98)
                };
            if let Some(ntex) = pbr.normal_texture.and_then(|id| scene.textures.get(id)) {
                if let Some(i) = interp {
                    let raw = ntex.sample_raw_linear(tuv[0], tuv[1]);
                    // Top-to-bottom RGBA8 row order (v=0 at top) requires negating OpenGL +Y.
                    let mx = raw[0] * 2.0 - 1.0;
                    let my = -(raw[1] * 2.0 - 1.0);
                    let mz = raw[2] * 2.0 - 1.0;
                    let (sin_r, cos_r) = pbr.pattern_rotation_deg.to_radians().sin_cos();
                    let rot_t = i.tangent * cos_r - i.bitangent * sin_r;
                    let rot_b = i.tangent * sin_r + i.bitangent * cos_r;
                    let perturbed = (rot_t * mx + rot_b * my + shading_n * mz).normalize_or_zero();
                    if perturbed.length_squared() > 0.5 {
                        if perturbed.dot(geom_n) > 1e-4 {
                            shading_n = perturbed;
                        } else {
                            let clamped = (perturbed - geom_n * (perturbed.dot(geom_n) - 1e-3))
                                .normalize_or_zero();
                            if clamped.dot(geom_n) > 1e-4 {
                                shading_n = clamped;
                            }
                        }
                    }
                }
            }

            if pbr.is_glass || (pbr.transparent && pbr.alpha < 0.95) {
                if glass_depth >= config.max_glass_depth {
                    break;
                }
                let effective_t = if pbr.transmission > 0.05 {
                    pbr.transmission
                } else {
                    (1.0 - pbr.alpha).clamp(0.4, 0.95)
                };
                let cos_i = shading_n.dot(-ray.dir).clamp(0.0, 1.0);
                let f = fresnel_schlick(cos_i, Vec3::splat(dielectric_f0(pbr.ior))).x;
                let p_refl = f.clamp(0.04, 0.96);

                if rng.next_f32() < p_refl {
                    let refl_dir =
                        (ray.dir - 2.0 * ray.dir.dot(shading_n) * shading_n).normalize_or_zero();
                    throughput *= f / p_refl;
                    last_was_specular = true;
                    ray = Ray::from_normalized(
                        world_pos + geom_n * RAY_ORIGIN_OFFSET_M,
                        refl_dir,
                        RAY_ORIGIN_OFFSET_M,
                        f32::INFINITY,
                    );
                    bounce += 1;
                    if bounce >= max_bounces {
                        break;
                    }
                } else {
                    let pane_tint =
                        Vec3::ONE.lerp(albedo.clamp(Vec3::splat(0.15), Vec3::ONE), 0.35);
                    let face_t =
                        Vec3::new(pane_tint.x.sqrt(), pane_tint.y.sqrt(), pane_tint.z.sqrt())
                            * effective_t.clamp(0.0, 0.99).sqrt();
                    throughput *= face_t;
                    last_was_specular = true;
                    ray = Ray::from_normalized(
                        world_pos + ray.dir * RAY_ORIGIN_OFFSET_M,
                        ray.dir,
                        RAY_ORIGIN_OFFSET_M,
                        f32::INFINITY,
                    );
                    glass_depth += 1;
                }
                if throughput.max_element() < 1e-4 {
                    break;
                }
                continue;
            }

            let emission = if pbr.is_emissive && (last_was_specular || config.light_samples == 0) {
                Some(Vec3::from_array(pbr.emission))
            } else {
                None
            };
            (
                world_pos,
                geom_n,
                shading_n,
                albedo,
                roughness,
                pbr.metallic,
                pbr.ior,
                false,
                emission,
                Some((hit.part_index, hit.hit.tri_index)),
            )
        };

        // Emissive surface self-contribution (skip diffuse indirect double-counting when NEE is active)
        if !recorded_aov {
            aov_albedo = albedo.clamp(Vec3::ZERO, Vec3::ONE);
            aov_normal = shading_n.normalize_or_zero();
            recorded_aov = true;
        }
        let dusk_t = ((0.28 - sky.sun_direction().z) / (0.28 - 0.02)).clamp(0.0, 1.0);
        let dusk_factor = dusk_t * dusk_t * (3.0 - 2.0 * dusk_t);
        let eff_light_boost =
            config.interior_light_boost.clamp(0.0, 4.0) * (1.0 + 1.4 * dusk_factor);
        if let Some(emit) = self_emission {
            accum += throughput * emit * eff_light_boost;
        }

        let v = -ray.dir;
        let shadow_origin = world_pos + geom_n * RAY_ORIGIN_OFFSET_M;

        // Direct solar illumination
        let sun_irrad = sky.sun_irradiance();
        if sun_irrad.max_element() > 0.0 {
            let sun_dir = if config.samples > 1 {
                rng.sample_cone(sky.sun_direction(), sky.sun_cos_radius())
            } else {
                sky.sun_direction()
            };
            let n_dot_l = shading_n.dot(sun_dir);
            if n_dot_l > 0.0 {
                let vis =
                    trace_shadow_transmittance(scene, shadow_origin, sun_dir, f32::INFINITY, None);
                if vis.max_element() > 0.0 {
                    let brdf = evaluate_cook_torrance(
                        shading_n, v, sun_dir, albedo, roughness, metallic, ior,
                    );
                    accum += throughput * brdf * sun_irrad * vis * n_dot_l;
                }
            }
        }

        // Direct interior emissive light fixtures (NEE)
        if !is_ground && !scene.lights.is_empty() && config.light_samples > 0 {
            let n_lights = config.light_samples;
            let inv_n = 1.0 / (n_lights as f32);
            for _ in 0..n_lights {
                let u_part = rng.next_f32();
                let u_tri = rng.next_f32();
                let u1 = rng.next_f32();
                let u2 = rng.next_f32();
                if let Some(sample) =
                    scene
                        .lights
                        .sample_near(shadow_origin, shading_n, u_part, u_tri, u1, u2)
                {
                    if hit_part_tri
                        .is_some_and(|(pi, ti)| sample.part_index == pi && sample.tri_index == ti)
                    {
                        continue;
                    }
                    let to_light = sample.pos - shadow_origin;
                    let dist_sq = to_light.length_squared();
                    if dist_sq <= 1e-6 {
                        continue;
                    }
                    let dist = dist_sq.sqrt();
                    let l_dir = to_light / dist;
                    let cos_surf = shading_n.dot(l_dir);
                    let cos_light = sample.normal.dot(-l_dir).abs();
                    if cos_surf > 0.0 && cos_light > 1e-4 {
                        let max_shadow_t = (dist - 1e-3).max(0.0);
                        let vis = trace_shadow_transmittance(
                            scene,
                            shadow_origin,
                            l_dir,
                            max_shadow_t,
                            Some((sample.part_index, sample.tri_index)),
                        );
                        if vis.max_element() > 0.0 {
                            let pdf_solid_angle = sample.pdf_area * dist_sq / cos_light;
                            if pdf_solid_angle > 1e-6 {
                                let brdf = evaluate_cook_torrance(
                                    shading_n, v, l_dir, albedo, roughness, metallic, ior,
                                );
                                accum += throughput
                                    * brdf
                                    * sample.emission
                                    * eff_light_boost
                                    * vis
                                    * (cos_surf / pdf_solid_angle)
                                    * inv_n;
                            }
                        }
                    }
                }
            }
        }

        // Exterior window light portal NEE with power-heuristic MIS
        if !is_ground && config.portal_samples > 0 && !scene.portals.is_empty() {
            let n_portals = config.portal_samples;
            let inv_np = 1.0 / (n_portals as f32);
            for _ in 0..n_portals {
                let u0 = rng.next_f32();
                let u1 = rng.next_f32();
                let u2 = rng.next_f32();
                if let Some(sample) = scene.portals.sample(u0, u1, u2) {
                    let to_portal = sample.pos - shadow_origin;
                    let dist_sq = to_portal.length_squared();
                    if dist_sq <= 0.04 {
                        continue;
                    }
                    let dist = dist_sq.sqrt();
                    let l_dir = to_portal / dist;
                    let cos_surf = shading_n.dot(l_dir);
                    let cos_portal = sample.normal.dot(-l_dir).abs();
                    if cos_surf > 0.0 && cos_portal > 1e-3 {
                        let vis = trace_shadow_transmittance(
                            scene,
                            shadow_origin,
                            l_dir,
                            f32::INFINITY,
                            None,
                        );
                        if vis.max_element() > 0.0 {
                            let pdf_portal_omega = sample.pdf_area * dist_sq / cos_portal;
                            if pdf_portal_omega > 1e-6 {
                                let brdf = evaluate_cook_torrance(
                                    shading_n, v, l_dir, albedo, roughness, metallic, ior,
                                );
                                let pdf_bsdf = pdf_cook_torrance(
                                    shading_n, v, l_dir, albedo, roughness, metallic, ior,
                                );
                                let w_mis = power_heuristic(pdf_portal_omega, pdf_bsdf);
                                accum += throughput
                                    * brdf
                                    * sky.sample_sky(l_dir)
                                    * vis
                                    * (cos_surf * w_mis / pdf_portal_omega)
                                    * inv_np;
                            }
                        }
                    }
                }
            }
        }

        // Optional direct-only ambient fill on primary bounce when enabled
        if bounce == 0 && config.sky_ambient_strength > 0.0 {
            let ambient_sky = sky.ambient_hemisphere(shading_n);
            let kd = albedo * (1.0 - metallic * 0.85);
            accum += throughput * kd * ambient_sky * config.sky_ambient_strength;
        }

        if bounce + 1 >= max_bounces {
            break;
        }

        if bounce >= 2 {
            let p_survive = (0.2126 * throughput.x + 0.7152 * throughput.y + 0.0722 * throughput.z)
                .clamp(0.05, 0.95);
            if rng.next_f32() > p_survive {
                break;
            }
            throughput /= p_survive;
        }

        let u0 = rng.next_f32();
        let u1 = rng.next_f32();
        let u2 = rng.next_f32();
        let Some(bsdf_sample) =
            sample_cook_torrance(shading_n, v, albedo, roughness, metallic, ior, u0, u1, u2)
        else {
            break;
        };
        let cos_next = shading_n.dot(bsdf_sample.dir);
        if cos_next <= 0.0 || bsdf_sample.pdf <= 1e-6 {
            break;
        }
        throughput *= bsdf_sample.f * (cos_next / bsdf_sample.pdf);
        if !throughput.is_finite() || throughput.max_element() < 1e-4 {
            break;
        }
        last_bsdf_pdf = bsdf_sample.pdf;
        last_was_specular = false;
        ray = Ray::from_normalized(
            shadow_origin,
            bsdf_sample.dir,
            RAY_ORIGIN_OFFSET_M,
            f32::INFINITY,
        );
        bounce += 1;
    }

    PathSample {
        radiance: clamp_firefly(accum, config.firefly_clamp),
        albedo: aov_albedo,
        normal: aov_normal,
    }
}

/// Evaluate one camera ray (delegates to [`trace_path`]).
pub fn shade_primary_ray(
    scene: &RtScene,
    sky: &PreethamSky,
    config: &RenderConfig,
    primary_ray: &Ray,
    rng: &mut Rng,
) -> Vec3 {
    trace_path(scene, sky, config, primary_ray, rng)
}

#[inline]
fn clamp_firefly(rgb: Vec3, max_lum: f32) -> Vec3 {
    let clean = Vec3::new(
        if rgb.x.is_finite() {
            rgb.x.max(0.0)
        } else {
            0.0
        },
        if rgb.y.is_finite() {
            rgb.y.max(0.0)
        } else {
            0.0
        },
        if rgb.z.is_finite() {
            rgb.z.max(0.0)
        } else {
            0.0
        },
    );
    if max_lum <= 0.0 {
        return clean;
    }
    let lum = 0.2126 * clean.x + 0.7152 * clean.y + 0.0722 * clean.z;
    if lum > max_lum {
        clean * (max_lum / lum)
    } else {
        clean
    }
}

/// Encode linear HDR RGB pixels into display-referred sRGB RGBA8 using ACES Filmic tone mapping.
pub fn encode_rgba8_preview(hdr_rgb: &[[f32; 3]], exposure_ev: f32) -> Vec<u8> {
    encode_rgba8(hdr_rgb, ToneMapper::AcesFilmic, exposure_ev)
}

/// Render `scene` from `camera` across all CPU cores using `rayon` tiles.
pub fn render_image(
    scene: &RtScene,
    camera: &Camera3D,
    config: &RenderConfig,
) -> Result<RenderOutput, String> {
    let cancel = AtomicBool::new(false);
    render_image_cancellable(scene, camera, config, &cancel)
}

/// Render `scene` from `camera` across parallel `rayon` tiles with cooperative cancellation.
pub fn render_image_cancellable(
    scene: &RtScene,
    camera: &Camera3D,
    config: &RenderConfig,
    cancel: &AtomicBool,
) -> Result<RenderOutput, String> {
    if config.width == 0 || config.height == 0 {
        return Err(format!(
            "Render dimensions must be positive (got {}x{})",
            config.width, config.height
        ));
    }
    if config.samples == 0 {
        return Err("Render sample count must be at least 1".to_string());
    }
    if config.tile_size == 0 {
        return Err("Render tile_size must be at least 1".to_string());
    }

    let pixel_count = (config.width as usize)
        .checked_mul(config.height as usize)
        .ok_or_else(|| "Render resolution overflows pixel count".to_string())?;

    let rt_cam = RtCamera::new(camera, config.width, config.height)?;
    let sky = PreethamSky::new(&config.sky);
    let start = Instant::now();

    let mut tiles: Vec<(u32, u32, u32, u32)> = Vec::new();
    let ts = config.tile_size;
    let mut ty = 0u32;
    while ty < config.height {
        let th = ts.min(config.height - ty);
        let mut tx = 0u32;
        while tx < config.width {
            let tw = ts.min(config.width - tx);
            tiles.push((tx, ty, tw, th));
            tx += ts;
        }
        ty += ts;
    }

    type TileBuffer = (
        u32,
        u32,
        u32,
        u32,
        Vec<[f32; 3]>,
        Vec<[f32; 3]>,
        Vec<[f32; 3]>,
    );
    let inv_samples = 1.0 / (config.samples as f32);
    let effective_threads = resolve_render_thread_count(config.max_threads, detected_cpu_threads());
    let pool = build_render_thread_pool(effective_threads)?;
    let tile_outputs: Vec<Option<TileBuffer>> = pool.install(|| {
        tiles
            .into_par_iter()
            .map(|(tx, ty, tw, th)| {
                if cancel.load(Ordering::Relaxed) {
                    return None;
                }
                let tile_len = (tw as usize) * (th as usize);
                let mut tile_buf = vec![[0.0f32; 3]; tile_len];
                let mut tile_alb = vec![[0.0f32; 3]; tile_len];
                let mut tile_nrm = vec![[0.0f32; 3]; tile_len];
                for dy in 0..th {
                    if cancel.load(Ordering::Relaxed) {
                        return None;
                    }
                    let py = ty + dy;
                    for dx in 0..tw {
                        let px = tx + dx;
                        let mut sum = Vec3::ZERO;
                        let mut sum_alb = Vec3::ZERO;
                        let mut sum_nrm = Vec3::ZERO;
                        for s in 0..config.samples {
                            let mut rng = Rng::for_pixel(px, py, s, config.seed);
                            let (ju, jv) = if config.samples == 1 {
                                (0.5, 0.5)
                            } else {
                                (rng.next_f32(), rng.next_f32())
                            };
                            let ray = rt_cam.generate_ray(px, py, ju, jv);
                            let sample = trace_path_with_aov(scene, &sky, config, &ray, &mut rng);
                            sum += sample.radiance;
                            sum_alb += sample.albedo;
                            sum_nrm += sample.normal;
                        }
                        let avg = sum * inv_samples;
                        let avg_alb = (sum_alb * inv_samples).clamp(Vec3::ZERO, Vec3::ONE);
                        let raw_n = sum_nrm * inv_samples;
                        let avg_n = if raw_n.length_squared() > 1e-6 {
                            raw_n.normalize()
                        } else {
                            Vec3::ZERO
                        };
                        let idx = (dy as usize) * (tw as usize) + (dx as usize);
                        tile_buf[idx] = avg.to_array();
                        tile_alb[idx] = avg_alb.to_array();
                        tile_nrm[idx] = avg_n.to_array();
                    }
                }
                Some((tx, ty, tw, th, tile_buf, tile_alb, tile_nrm))
            })
            .collect()
    });

    let mut hdr_rgb = vec![[0.0f32; 3]; pixel_count];
    let mut aov_albedo = vec![[0.0f32; 3]; pixel_count];
    let mut aov_normal = vec![[0.0f32; 3]; pixel_count];
    let mut cancelled = cancel.load(Ordering::Relaxed);
    for entry in tile_outputs {
        let Some((tx, ty, tw, th, tile_buf, tile_alb, tile_nrm)) = entry else {
            cancelled = true;
            continue;
        };
        for dy in 0..th {
            let src_row = (dy as usize) * (tw as usize);
            let dst_row = ((ty + dy) as usize) * (config.width as usize) + (tx as usize);
            hdr_rgb[dst_row..dst_row + (tw as usize)]
                .copy_from_slice(&tile_buf[src_row..src_row + (tw as usize)]);
            aov_albedo[dst_row..dst_row + (tw as usize)]
                .copy_from_slice(&tile_alb[src_row..src_row + (tw as usize)]);
            aov_normal[dst_row..dst_row + (tw as usize)]
                .copy_from_slice(&tile_nrm[src_row..src_row + (tw as usize)]);
        }
    }

    let rgba8 = encode_rgba8(&hdr_rgb, config.tone_mapper, config.exposure_ev);
    let elapsed_ms = start.elapsed().as_secs_f64() * 1000.0;

    Ok(RenderOutput {
        width: config.width,
        height: config.height,
        samples: config.samples,
        effective_threads,
        hdr_rgb,
        aov_albedo,
        aov_normal,
        rgba8,
        elapsed_ms,
        cancelled,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use estisketch_3d_core::materials::{
        glass_material, light_diffuser_material, wall_finish_material,
    };
    use estisketch_3d_core::{
        build_scene_mesh_with_assets, MaterialDef, MeshBuilder, PartFlags, SceneIR, SceneState,
    };

    use crate::sky::SunConfig;

    fn make_floor_part(mat: MaterialDef) -> estisketch_3d_core::MeshPart {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(
            Vec3::new(0.0, 0.0, -0.05),
            0.0,
            Vec3::ZERO,
            Vec3::new(4.0, 4.0, 0.1),
        );
        mb.into_part("floor", "room", "lvl_0", "Floor", PartFlags::default(), mat)
            .unwrap()
    }

    fn make_wall_or_pane(y: f32, mat: MaterialDef) -> estisketch_3d_core::MeshPart {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(
            Vec3::new(0.0, y, 1.5),
            0.0,
            Vec3::ZERO,
            Vec3::new(8.0, 0.1, 3.0),
        );
        mb.into_part(
            "barrier",
            "opening",
            "lvl_0",
            "Pane",
            PartFlags::default(),
            mat,
        )
        .unwrap()
    }

    fn trace_floor_pixel(scene: &RtScene, sky_cfg: &SkyConfig) -> Vec3 {
        let cam = Camera3D {
            mode: CameraMode::Orbit,
            target: Vec3::new(0.0, 0.0, 0.0),
            yaw_rad: -std::f32::consts::FRAC_PI_2,
            pitch_rad: 1.45,
            distance_m: 4.0,
            ..Camera3D::default()
        };
        let cfg = RenderConfig {
            width: 16,
            height: 16,
            samples: 4,
            max_bounces: 1,
            light_samples: 2,
            portal_samples: 0,
            sky_ambient_strength: 0.0,
            sky: sky_cfg.clone(),
            ..RenderConfig::default()
        };
        let out = render_image(scene, &cam, &cfg).unwrap();
        let center = out.hdr_rgb[8 * 16 + 8];
        Vec3::from_array(center)
    }

    use estisketch_3d_core::CameraMode;

    #[test]
    fn glass_window_transmits_sunlight_unlike_opaque_wall() {
        let sky_cfg = SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 180.0,
                elevation_deg: 45.0,
            },
            ..SkyConfig::default()
        };

        // Open floor
        let open_mesh = BuiltSceneMesh {
            parts: vec![make_floor_part(wall_finish_material("Drywall", None))],
            ..BuiltSceneMesh::default()
        };
        let open_scene = RtScene::new(open_mesh, TextureLibrary::new(), PickFilter::default());
        let rad_open = trace_floor_pixel(&open_scene, &sky_cfg);

        // Floor behind glass pane blocking the sun ray from -Y (azimuth 180 deg)
        let glass_mesh = BuiltSceneMesh {
            parts: vec![
                make_floor_part(wall_finish_material("Drywall", None)),
                make_wall_or_pane(-1.5, glass_material()),
            ],
            ..BuiltSceneMesh::default()
        };
        let glass_scene = RtScene::new(glass_mesh, TextureLibrary::new(), PickFilter::default());
        let rad_glass = trace_floor_pixel(&glass_scene, &sky_cfg);

        // Floor behind opaque wall blocking the sun ray
        let opaque_mesh = BuiltSceneMesh {
            parts: vec![
                make_floor_part(wall_finish_material("Drywall", None)),
                make_wall_or_pane(-1.5, wall_finish_material("Brick", None)),
            ],
            ..BuiltSceneMesh::default()
        };
        let opaque_scene = RtScene::new(opaque_mesh, TextureLibrary::new(), PickFilter::default());
        let rad_opaque = trace_floor_pixel(&opaque_scene, &sky_cfg);

        assert!(rad_open.length() > rad_glass.length());
        assert!(rad_glass.length() > 0.5 * rad_open.length());
        assert!(rad_glass.length() > rad_opaque.length() + 0.5);
        assert!(rad_opaque.length() < 1e-4);
    }

    #[test]
    fn emissive_fixture_illuminates_dark_room_and_casts_shadows() {
        let night_sky = SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 180.0,
                elevation_deg: -15.0,
            },
            ..SkyConfig::default()
        };

        let mut light_mb = MeshBuilder::new();
        light_mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 2.5),
            0.0,
            Vec3::ZERO,
            Vec3::new(0.6, 0.6, 0.1),
        );
        let light_part = light_mb
            .into_part(
                "lamp",
                "fixture",
                "lvl_0",
                "Diffuser",
                PartFlags::default(),
                light_diffuser_material(),
            )
            .unwrap();

        let lit_mesh = BuiltSceneMesh {
            parts: vec![
                make_floor_part(wall_finish_material("Drywall", None)),
                light_part.clone(),
            ],
            ..BuiltSceneMesh::default()
        };
        let lit_scene = RtScene::new(lit_mesh, TextureLibrary::new(), PickFilter::default());
        let rad_lit = trace_floor_pixel(&lit_scene, &night_sky);
        assert!(rad_lit.length() > 0.1);

        // Place an opaque baffle between the ceiling light (z=2.5) and floor (z=0.0)
        let mut baffle_mb = MeshBuilder::new();
        baffle_mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 1.2),
            0.0,
            Vec3::ZERO,
            Vec3::new(1.5, 1.5, 0.05),
        );
        let baffle_part = baffle_mb
            .into_part(
                "baffle",
                "wall",
                "lvl_0",
                "Body",
                PartFlags::default(),
                wall_finish_material("Drywall", None),
            )
            .unwrap();

        // Camera below baffle looking at center floor
        let cam = Camera3D {
            mode: CameraMode::Walkthrough,
            walk_eye: Vec3::new(0.0, -1.5, 0.6),
            walk_yaw_rad: std::f32::consts::FRAC_PI_2,
            walk_pitch_rad: -0.35,
            ..Camera3D::default()
        };

        let cfg = RenderConfig {
            width: 16,
            height: 16,
            samples: 4,
            light_samples: 2,
            sky_ambient_strength: 0.0,
            seed: 7,
            sky: night_sky,
            ..RenderConfig::default()
        };

        let unblocked_out = render_image(&lit_scene, &cam, &cfg).unwrap();
        let blocked_mesh = BuiltSceneMesh {
            parts: vec![
                make_floor_part(wall_finish_material("Drywall", None)),
                light_part,
                baffle_part,
            ],
            ..BuiltSceneMesh::default()
        };
        let blocked_scene =
            RtScene::new(blocked_mesh, TextureLibrary::new(), PickFilter::default());
        let blocked_out = render_image(&blocked_scene, &cam, &cfg).unwrap();

        let unblocked_lum: f32 = unblocked_out
            .hdr_rgb
            .iter()
            .map(|c| c[0] + c[1] + c[2])
            .sum();
        let blocked_lum: f32 = blocked_out.hdr_rgb.iter().map(|c| c[0] + c[1] + c[2]).sum();
        assert!(unblocked_lum > blocked_lum + 0.5);
    }

    #[test]
    fn render_image_is_deterministic_cancellable_and_textured() {
        let json_payload = r#"{
            "schema_version": 1,
            "plan_center_in": [0.0, 0.0],
            "levels": [
                {"id": "lvl_0", "name": "Floor 1", "elevation_m": 0.0, "height_m": 2.7, "floor_thickness_m": 0.2}
            ],
            "walls": [{
                "id": "w1",
                "level_id": "lvl_0",
                "segments": [{
                    "seg_index": 0,
                    "start_m": [-2.0, 1.0],
                    "end_m": [2.0, 1.0],
                    "thickness_m": 0.15,
                    "height_start_m": 2.7,
                    "height_end_m": 2.7,
                    "left_angle_rad": 0.0,
                    "right_angle_rad": 0.0,
                    "exterior": true,
                    "left_finish": "Drywall",
                    "right_finish": "Siding"
                }]
            }],
            "rooms": [{
                "id": "r1",
                "level_id": "lvl_0",
                "name": "Room",
                "outer_m": [[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]],
                "z_top_m": 0.0,
                "thickness_m": 0.2,
                "ceiling_z_m": 2.7
            }]
        }"#;
        let scene_ir: SceneIR = serde_json::from_str(json_payload).unwrap();
        let mut state = SceneState::new();
        state.load_scene(scene_ir).unwrap();
        let built = build_scene_mesh_with_assets(&state, None);

        let rt_scene = RtScene::new(built, TextureLibrary::new(), PickFilter::default());
        let mut cam = Camera3D::default();
        cam.fit_bounds(rt_scene.mesh.bounds_min, rt_scene.mesh.bounds_max);
        let cfg = RenderConfig {
            width: 64,
            height: 48,
            samples: 4,
            tile_size: 16,
            ..RenderConfig::default()
        };

        let out_a = render_image(&rt_scene, &cam, &cfg).unwrap();
        let out_b = render_image(&rt_scene, &cam, &cfg).unwrap();
        assert!(!out_a.cancelled);
        assert_eq!(out_a.rgba8.len(), 64 * 48 * 4);
        assert_eq!(out_a.rgba8, out_b.rgba8);

        let pre_cancel = AtomicBool::new(true);
        let out_cancelled = render_image_cancellable(&rt_scene, &cam, &cfg, &pre_cancel).unwrap();
        assert!(out_cancelled.cancelled);

        let invalid_cfg = RenderConfig {
            width: 0,
            ..cfg.clone()
        };
        assert!(render_image(&rt_scene, &cam, &invalid_cfg).is_err());

        // Textured surface modulation check
        let mut tex_lib = TextureLibrary::new();
        tex_lib
            .insert_rgba8("blue_tex", 1, 1, vec![30, 80, 240, 255])
            .unwrap();
        let tex_mat = MaterialDef {
            name: "BlueWall".to_string(),
            base_color: [1.0, 1.0, 1.0, 1.0],
            albedo_texture: Some("blue_tex".to_string()),
            ..MaterialDef::default()
        };
        let tex_mesh = BuiltSceneMesh {
            parts: vec![make_floor_part(tex_mat)],
            ..BuiltSceneMesh::default()
        };
        let tex_scene = RtScene::new(tex_mesh, tex_lib, PickFilter::default());
        let px = trace_floor_pixel(
            &tex_scene,
            &SkyConfig {
                sun: SunConfig::Angles {
                    north_angle_deg: 0.0,
                    azimuth_deg: 180.0,
                    elevation_deg: 60.0,
                },
                ..SkyConfig::default()
            },
        );
        assert!(px.z > px.x * 3.0);

        // Untinted albedo_texture_is_tinted = false ignores dark base_color
        let mut tex_lib_untint = TextureLibrary::new();
        tex_lib_untint
            .insert_rgba8("white_tex", 1, 1, vec![255, 255, 255, 255])
            .unwrap();
        let untinted_mat = MaterialDef {
            name: "UntintedBrick".to_string(),
            base_color: [0.05, 0.05, 0.05, 1.0],
            albedo_texture: Some("white_tex".to_string()),
            albedo_texture_is_tinted: false,
            ..MaterialDef::default()
        };
        let untinted_mesh = BuiltSceneMesh {
            parts: vec![make_floor_part(untinted_mat)],
            ..BuiltSceneMesh::default()
        };
        let untinted_scene = RtScene::new(untinted_mesh, tex_lib_untint, PickFilter::default());
        let sun_60 = SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 180.0,
                elevation_deg: 60.0,
            },
            ..SkyConfig::default()
        };
        let px_untinted = trace_floor_pixel(&untinted_scene, &sun_60);
        assert!(
            px_untinted.x > 0.25,
            "untinted texture should ignore dark base_color, got {px_untinted:?}"
        );

        // Roughness & OpenGL +Y normal map perturbation check:
        // Height drop along +v (downward row) in OpenGL +Y has G < 128 -> tilts toward +bitangent (+Y),
        // brightening when sun is in +Y (azimuth 0) compared to flat or -Y-tilted normal.
        let mut nrm_lib = TextureLibrary::new();
        nrm_lib
            .insert_rgba8("slope_pos_v", 1, 1, vec![128, 30, 210, 255])
            .unwrap();
        nrm_lib
            .insert_rgba8("gloss_rough", 1, 1, vec![20, 20, 20, 255])
            .unwrap();
        let flat_mat = MaterialDef {
            name: "FlatRef".to_string(),
            base_color: [0.7, 0.7, 0.7, 1.0],
            roughness: 0.9,
            ..MaterialDef::default()
        };
        let tilted_mat = MaterialDef {
            name: "TiltedNorm".to_string(),
            base_color: [0.7, 0.7, 0.7, 1.0],
            roughness: 0.9,
            normal_texture: Some("slope_pos_v".to_string()),
            roughness_texture: Some("gloss_rough".to_string()),
            ..MaterialDef::default()
        };
        let low_north_sun = SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 0.0,
                elevation_deg: 20.0,
            },
            ..SkyConfig::default()
        };
        let flat_scene = RtScene::new(
            BuiltSceneMesh {
                parts: vec![make_floor_part(flat_mat)],
                ..BuiltSceneMesh::default()
            },
            TextureLibrary::new(),
            PickFilter::default(),
        );
        let tilted_scene = RtScene::new(
            BuiltSceneMesh {
                parts: vec![make_floor_part(tilted_mat)],
                ..BuiltSceneMesh::default()
            },
            nrm_lib,
            PickFilter::default(),
        );
        let px_flat = trace_floor_pixel(&flat_scene, &low_north_sun);
        let px_tilted = trace_floor_pixel(&tilted_scene, &low_north_sun);
        assert!(
            px_tilted.length() > px_flat.length() * 1.15,
            "OpenGL +Y G<128 normal must tilt toward +Y (+bitangent), flat={px_flat:?} tilted={px_tilted:?}"
        );

        // Degenerate UVs (all [0, 0]) with normal_texture must not produce NaN
        let mut deg_mb = MeshBuilder::new();
        let a = Vec3::new(-2.0, -2.0, 0.0);
        let b = Vec3::new(2.0, -2.0, 0.0);
        let c = Vec3::new(2.0, 2.0, 0.0);
        let d = Vec3::new(-2.0, 2.0, 0.0);
        deg_mb.push_tri(a, b, c, [[0.0, 0.0]; 3]);
        deg_mb.push_tri(a, c, d, [[0.0, 0.0]; 3]);
        let mut deg_lib = TextureLibrary::new();
        deg_lib
            .insert_rgba8("nrm", 1, 1, vec![200, 50, 220, 255])
            .unwrap();
        let deg_part = deg_mb
            .into_part(
                "deg",
                "floor",
                "lvl_0",
                "Deg",
                PartFlags::default(),
                MaterialDef {
                    name: "Deg".to_string(),
                    normal_texture: Some("nrm".to_string()),
                    ..MaterialDef::default()
                },
            )
            .unwrap();
        let deg_scene = RtScene::new(
            BuiltSceneMesh {
                parts: vec![deg_part],
                ..BuiltSceneMesh::default()
            },
            deg_lib,
            PickFilter::default(),
        );
        let px_deg = trace_floor_pixel(&deg_scene, &sun_60);
        assert!(px_deg.is_finite());
    }

    #[test]
    fn multi_bounce_gi_brightens_indirect_shadow() {
        let night_sky = SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 180.0,
                elevation_deg: -15.0,
            },
            ..SkyConfig::default()
        };

        // Light on the floor pointing upward at a white bounce wall/ceiling; a baffle blocks
        // direct light from reaching the test patch on the right side of the floor.
        let mut light_mb = MeshBuilder::new();
        light_mb.push_oriented_box(
            Vec3::new(-1.2, 0.0, 0.15),
            0.0,
            Vec3::ZERO,
            Vec3::new(0.8, 1.5, 0.1),
        );
        let light_part = light_mb
            .into_part(
                "uplight",
                "fixture",
                "lvl_0",
                "Diffuser",
                PartFlags::default(),
                light_diffuser_material(),
            )
            .unwrap();

        let mut ceiling_mb = MeshBuilder::new();
        ceiling_mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 2.5),
            0.0,
            Vec3::ZERO,
            Vec3::new(4.0, 4.0, 0.1),
        );
        let ceiling_part = ceiling_mb
            .into_part(
                "ceil",
                "room",
                "lvl_0",
                "Ceiling",
                PartFlags::default(),
                wall_finish_material("Drywall", None),
            )
            .unwrap();

        let mut divider_mb = MeshBuilder::new();
        divider_mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 0.75),
            0.0,
            Vec3::ZERO,
            Vec3::new(0.1, 4.0, 1.5),
        );
        let divider_part = divider_mb
            .into_part(
                "div",
                "wall",
                "lvl_0",
                "LeftFace",
                PartFlags::default(),
                wall_finish_material("Drywall", None),
            )
            .unwrap();

        let mesh = BuiltSceneMesh {
            parts: vec![
                make_floor_part(wall_finish_material("Drywall", None)),
                light_part,
                ceiling_part,
                divider_part,
            ],
            ..BuiltSceneMesh::default()
        };
        let scene = RtScene::new(mesh, TextureLibrary::new(), PickFilter::default());
        let cam = Camera3D {
            mode: CameraMode::Walkthrough,
            walk_eye: Vec3::new(1.0, -1.5, 1.1),
            walk_yaw_rad: std::f32::consts::FRAC_PI_2,
            walk_pitch_rad: -0.6,
            ..Camera3D::default()
        };
        let cfg_direct = RenderConfig {
            width: 24,
            height: 24,
            samples: 16,
            max_bounces: 1,
            light_samples: 2,
            portal_samples: 0,
            sky_ambient_strength: 0.0,
            sky: night_sky.clone(),
            ..RenderConfig::default()
        };
        let cfg_gi = RenderConfig {
            max_bounces: 4,
            ..cfg_direct.clone()
        };

        let out_direct = render_image(&scene, &cam, &cfg_direct).unwrap();
        let out_gi = render_image(&scene, &cam, &cfg_gi).unwrap();
        let sum_direct: f32 = out_direct.hdr_rgb.iter().map(|c| c[0] + c[1] + c[2]).sum();
        let sum_gi: f32 = out_gi.hdr_rgb.iter().map(|c| c[0] + c[1] + c[2]).sum();
        assert!(sum_gi > sum_direct + 0.5);
    }

    #[test]
    fn portal_nee_illuminates_interior_through_window() {
        let json_payload = r#"{
            "schema_version": 1,
            "plan_center_in": [0.0, 0.0],
            "levels": [
                {"id": "lvl_0", "name": "Floor 1", "elevation_m": 0.0, "height_m": 2.7, "floor_thickness_m": 0.2}
            ],
            "walls": [
                {
                    "id": "w_north", "level_id": "lvl_0",
                    "segments": [{
                        "seg_index": 0, "start_m": [-2.0, 2.0], "end_m": [2.0, 2.0],
                        "thickness_m": 0.15, "height_start_m": 2.7, "height_end_m": 2.7,
                        "left_angle_rad": 0.0, "right_angle_rad": 0.0, "exterior": true,
                        "left_finish": "Drywall", "right_finish": "Siding",
                        "opening_cuts": [{"opening_id": "win_n", "x0_m": 1.2, "x1_m": 2.8, "z0_m": 0.8, "z1_m": 2.2}]
                    }]
                },
                {
                    "id": "w_south", "level_id": "lvl_0",
                    "segments": [{
                        "seg_index": 0, "start_m": [2.0, -2.0], "end_m": [-2.0, -2.0],
                        "thickness_m": 0.15, "height_start_m": 2.7, "height_end_m": 2.7,
                        "left_angle_rad": 0.0, "right_angle_rad": 0.0, "exterior": true,
                        "left_finish": "Drywall", "right_finish": "Siding"
                    }]
                },
                {
                    "id": "w_east", "level_id": "lvl_0",
                    "segments": [{
                        "seg_index": 0, "start_m": [2.0, 2.0], "end_m": [2.0, -2.0],
                        "thickness_m": 0.15, "height_start_m": 2.7, "height_end_m": 2.7,
                        "left_angle_rad": 0.0, "right_angle_rad": 0.0, "exterior": true,
                        "left_finish": "Drywall", "right_finish": "Siding"
                    }]
                },
                {
                    "id": "w_west", "level_id": "lvl_0",
                    "segments": [{
                        "seg_index": 0, "start_m": [-2.0, -2.0], "end_m": [-2.0, 2.0],
                        "thickness_m": 0.15, "height_start_m": 2.7, "height_end_m": 2.7,
                        "left_angle_rad": 0.0, "right_angle_rad": 0.0, "exterior": true,
                        "left_finish": "Drywall", "right_finish": "Siding"
                    }]
                }
            ],
            "openings": [{
                "id": "win_n", "kind": "window", "host_wall_id": "w_north", "host_seg_index": 0,
                "x_local_m": 1.2, "z_local_m": 0.8, "width_m": 1.6, "depth_m": 0.15, "height_m": 1.4,
                "style": "double_hung"
            }],
            "rooms": [{
                "id": "r1", "level_id": "lvl_0", "name": "Room",
                "outer_m": [[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]],
                "z_top_m": 0.0, "thickness_m": 0.2, "ceiling_z_m": 2.7
            }]
        }"#;
        let scene_ir: SceneIR = serde_json::from_str(json_payload).unwrap();
        let mut state = SceneState::new();
        state.load_scene(scene_ir).unwrap();
        let built = build_scene_mesh_with_assets(&state, None);
        assert_eq!(built.portals().len(), 1);

        let rt_scene = RtScene::new(built, TextureLibrary::new(), PickFilter::default());
        assert_eq!(rt_scene.portals.len(), 1);

        let cam = Camera3D {
            mode: CameraMode::Walkthrough,
            walk_eye: Vec3::new(0.0, -1.2, 1.4),
            walk_yaw_rad: std::f32::consts::FRAC_PI_2,
            walk_pitch_rad: -0.25,
            ..Camera3D::default()
        };
        let cfg = RenderConfig {
            width: 32,
            height: 24,
            samples: 8,
            max_bounces: 4,
            portal_samples: 1,
            sky_ambient_strength: 0.0,
            ..RenderConfig::default()
        };
        let out = render_image(&rt_scene, &cam, &cfg).unwrap();
        let total_lum: f32 = out.hdr_rgb.iter().map(|c| c[0] + c[1] + c[2]).sum();
        assert!(total_lum > 1.0 && total_lum.is_finite());
    }

    #[test]
    fn procedural_material_adds_surface_variation_and_ground_plane_casts_shadows() {
        use estisketch_3d_core::materials::roof_material;

        // Render a roof shingle plane closely so tab/course variation is visible across pixels
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 1.0),
            0.0,
            Vec3::ZERO,
            Vec3::new(4.0, 4.0, 0.2),
        );
        let shingle_part = mb
            .into_part(
                "roof_1",
                "roof",
                "lvl_0",
                "Deck",
                PartFlags::default(),
                roof_material("asphalt_shingle"),
            )
            .unwrap();
        let mut mesh = BuiltSceneMesh {
            parts: vec![shingle_part],
            ..BuiltSceneMesh::default()
        };
        mesh.recompute_bounds();
        let scene = RtScene::new(mesh, TextureLibrary::new(), PickFilter::default());

        let cam = Camera3D {
            mode: CameraMode::Orbit,
            target: Vec3::new(0.0, 0.0, 1.1),
            yaw_rad: -std::f32::consts::FRAC_PI_2,
            pitch_rad: 1.4,
            distance_m: 3.5,
            ..Camera3D::default()
        };
        let cfg = RenderConfig {
            width: 32,
            height: 32,
            samples: 4,
            max_bounces: 1,
            ground_plane: false,
            ..RenderConfig::default()
        };
        let out = render_image(&scene, &cam, &cfg).unwrap();
        let first = out.hdr_rgb[0];
        let max_diff = out
            .hdr_rgb
            .iter()
            .map(|c| {
                (c[0] - first[0])
                    .abs()
                    .max((c[1] - first[1]).abs())
                    .max((c[2] - first[2]).abs())
            })
            .fold(0.0f32, f32::max);
        assert!(
            max_diff > 0.01,
            "expected shingle procedural variation across pixels"
        );

        // Virtual ground plane receives a crisp shadow behind an opaque structure
        let mut box_mb = MeshBuilder::new();
        box_mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 1.0),
            0.0,
            Vec3::ZERO,
            Vec3::new(2.0, 2.0, 2.0),
        );
        let box_part = box_mb
            .into_part(
                "house",
                "wall",
                "lvl_0",
                "LeftFace",
                PartFlags::default(),
                wall_finish_material("Drywall", None),
            )
            .unwrap();
        let mut ground_mesh = BuiltSceneMesh {
            parts: vec![box_part],
            ..BuiltSceneMesh::default()
        };
        ground_mesh.recompute_bounds();
        let ground_scene = RtScene::new(ground_mesh, TextureLibrary::new(), PickFilter::default());

        let sky = PreethamSky::new(&SkyConfig {
            sun: SunConfig::Angles {
                north_angle_deg: 0.0,
                azimuth_deg: 180.0,
                elevation_deg: 35.0,
            },
            ..SkyConfig::default()
        });
        let ground_cfg = RenderConfig {
            max_bounces: 1,
            ground_plane: true,
            sky: SkyConfig {
                sun: SunConfig::Angles {
                    north_angle_deg: 0.0,
                    azimuth_deg: 180.0,
                    elevation_deg: 35.0,
                },
                ..SkyConfig::default()
            },
            ..RenderConfig::default()
        };
        let mut rng_a = Rng::from_seed(1);
        let mut rng_b = Rng::from_seed(1);
        // Sun comes from -Y, so +Y (0, +2.0) is in shadow and -Y (0, -2.5) is sunlit
        let r_shadow = Ray::new(Vec3::new(0.0, 2.0, 2.0), Vec3::NEG_Z).unwrap();
        let r_sunlit = Ray::new(Vec3::new(0.0, -2.5, 2.0), Vec3::NEG_Z).unwrap();
        let col_shadow = trace_path(&ground_scene, &sky, &ground_cfg, &r_shadow, &mut rng_a);
        let col_sunlit = trace_path(&ground_scene, &sky, &ground_cfg, &r_sunlit, &mut rng_b);
        assert!(col_sunlit.length() > col_shadow.length() * 2.0);
    }

    #[test]
    fn thread_cap_helpers_reserve_ui_cores_and_clamp() {
        let cases = [
            (0, 1),
            (1, 1),
            (2, 1),
            (3, 2),
            (4, 3),
            (5, 3),
            (6, 4),
            (8, 6),
            (16, 14),
        ];
        for (avail, expected) in cases {
            assert_eq!(default_gentle_thread_count(avail), expected);
            assert_eq!(resolve_render_thread_count(None, avail), expected);
            assert_eq!(resolve_render_thread_count(Some(0), avail), expected);
        }
        assert_eq!(resolve_render_thread_count(Some(1), 8), 1);
        assert_eq!(resolve_render_thread_count(Some(4), 8), 4);
        assert_eq!(resolve_render_thread_count(Some(64), 8), 8);
        assert!(detected_cpu_threads() >= 1);
    }

    #[test]
    fn render_image_emits_finite_albedo_and_normal_aovs() {
        let scene = make_floor_part(wall_finish_material("Brick", None));
        let mut mesh = estisketch_3d_core::BuiltSceneMesh {
            parts: vec![scene],
            ..estisketch_3d_core::BuiltSceneMesh::default()
        };
        mesh.recompute_bounds();
        let rt_scene = RtScene::new(
            mesh,
            TextureLibrary::new(),
            estisketch_3d_core::PickFilter::default(),
        );
        let mut cam = Camera3D::default();
        cam.set_preset(
            estisketch_3d_core::CameraPreset::Front,
            [-2.0, -2.0, 0.0],
            [2.0, 2.0, 1.0],
        );
        let cfg = RenderConfig {
            width: 32,
            height: 24,
            samples: 2,
            ground_plane: false,
            ..RenderConfig::default()
        };
        let out = render_image(&rt_scene, &cam, &cfg).unwrap();
        assert_eq!(out.aov_albedo.len(), 32 * 24);
        assert_eq!(out.aov_normal.len(), 32 * 24);
        let mut hit_count = 0usize;
        let mut sky_count = 0usize;
        for (a, n) in out.aov_albedo.iter().zip(out.aov_normal.iter()) {
            assert!(a.iter().all(|v| v.is_finite() && *v >= 0.0 && *v <= 1.0));
            assert!(n.iter().all(|v| v.is_finite()));
            let nlen = (n[0] * n[0] + n[1] * n[1] + n[2] * n[2]).sqrt();
            if nlen > 0.5 {
                assert!((nlen - 1.0).abs() < 1e-3);
                hit_count += 1;
            } else {
                assert_eq!(*n, [0.0, 0.0, 0.0]);
                sky_count += 1;
            }
        }
        assert!(hit_count > 0);
        assert!(sky_count > 0);
    }
}
