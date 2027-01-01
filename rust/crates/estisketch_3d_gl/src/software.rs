//! Pure-Rust multi-threaded CPU software 3D rasterizer matching `GlRenderer` shaders.
//!
//! Provides a zero-dependency fallback when OpenGL 3.3 Core is unavailable (for example
//! inside Windows VMs or headless environments without EGL/GPU drivers). All world
//! coordinates use **meters** in a right-handed **Z-up** coordinate frame, matching
//! `GlRenderer` and `SceneIR`.

use std::f32::consts::PI;

use estisketch_3d_core::{
    evaluate_ground_macro_modulation, evaluate_procedural_srgb, is_part_visible, MaterialDef,
    MaterialStyle, PickFilter,
};
use glam::{Mat4, Vec2, Vec3, Vec4};
use rayon::prelude::*;

use crate::{
    compute_light_vp, extract_point_lights, GlRenderer, GpuPointLight, OffscreenImage, RenderStyle,
    TexturePayload, MAX_POINT_LIGHTS,
};

const TILE_SIZE: usize = 32;
const TILE_PIXELS: usize = TILE_SIZE * TILE_SIZE;
const SHADOW_SIZE: usize = 512;
const GROUND_HALF_EXTENT_M: f32 = 220.0;

#[derive(Copy, Clone)]
struct ClipVertex {
    clip: Vec4,
    world_pos: Vec3,
    normal: Vec3,
    uv: Vec2,
}

impl ClipVertex {
    #[inline]
    fn lerp(self, other: Self, t: f32) -> Self {
        Self {
            clip: self.clip + (other.clip - self.clip) * t,
            world_pos: self.world_pos + (other.world_pos - self.world_pos) * t,
            normal: self.normal + (other.normal - self.normal) * t,
            uv: self.uv + (other.uv - self.uv) * t,
        }
    }
}

#[derive(Copy, Clone)]
struct ScreenVertex {
    sx: f32,
    sy: f32,
    depth: f32,
    inv_w: f32,
    world_pos_ow: Vec3,
    normal_ow: Vec3,
    uv_ow: Vec2,
}

#[derive(Copy, Clone)]
struct ProjectedTri {
    v0: ScreenVertex,
    v1: ScreenVertex,
    v2: ScreenVertex,
    inv_area: f32,
    part_idx: u32,
    alpha_ovr: f32,
}

struct SwPartMeta<'a> {
    material: &'a MaterialDef,
    highlight_mode: i32,
    is_glass: bool,
    base_rgb: Vec3,
    emission: Vec3,
    albedo_tex: Option<&'a TexturePayload>,
    rough_tex: Option<&'a TexturePayload>,
}

struct ShadowMap {
    size: usize,
    light_vp: Mat4,
    depths: Vec<f32>,
}

impl ShadowMap {
    #[inline]
    fn sample_pcf(&self, world_pos: Vec3, n: Vec3, l: Vec3) -> f32 {
        let lp = self.light_vp * world_pos.extend(1.0);
        let inv_w = 1.0 / lp.w.max(1e-4);
        let px = (lp.x * inv_w) * 0.5 + 0.5;
        let py = (lp.y * inv_w) * 0.5 + 0.5;
        let pz = (lp.z * inv_w) * 0.5 + 0.5;
        if !(0.0..=1.0).contains(&px) || !(0.0..=1.0).contains(&py) || pz > 1.0 {
            return 0.0;
        }
        let bias = (0.0035 * (1.0 - n.dot(l).max(0.0))).max(0.0012);
        let max_idx = (self.size - 1) as i32;
        let fx = px * max_idx as f32;
        let fy = py * max_idx as f32;
        let ix = fx as i32;
        let iy = fy as i32;
        let ref_z = pz - bias;
        let mut occluded = 0.0f32;
        // 4-tap rotated PCF gives soft shadow edges at low CPU cost.
        const OFFSETS: [(i32, i32); 4] = [(0, 0), (1, 0), (0, 1), (1, 1)];
        for (ox, oy) in OFFSETS {
            let sx = (ix + ox).clamp(0, max_idx) as usize;
            let sy = (iy + oy).clamp(0, max_idx) as usize;
            if ref_z > self.depths[sy * self.size + sx] {
                occluded += 0.25;
            }
        }
        occluded
    }
}

/// Render `renderer`'s active scene on the CPU to a top-left-origin RGBA8 image.
///
/// Matches `GlRenderer::render_gl`'s camera projection, Dollhouse/auto-hide roof filtering,
/// `RenderStyle`, ghost shell, selection/hover highlights, transform previews, and directional
/// sun lighting without requiring an OpenGL context.
///
/// Dimensions `width` and `height` are clamped to at least `1` pixel. When `shadows` is `true`,
/// a `512 × 512` directional sun shadow map is rasterized before shading.
pub fn render_software(
    renderer: &GlRenderer,
    width: u32,
    height: u32,
    shadows: bool,
) -> Result<OffscreenImage, String> {
    let w = width.max(1) as usize;
    let h = height.max(1) as usize;
    let aspect = (w as f32) / (h as f32);

    let view = renderer.camera.view_matrix();
    let proj = renderer.camera.proj_matrix(aspect);
    let vp = proj * view;
    let inv_vp = vp.inverse();
    let cam_pos = renderer.camera.eye_pos();
    let sun_dir = renderer.active_sun_direction().normalize_or_zero();
    let filter = renderer.active_pick_filter();
    let style = renderer.render_style;
    let style_int = style as i32;
    let is_xray = style == RenderStyle::XRay;
    let is_ghost_shell = renderer.ghost_shell;
    let ground_z_m = renderer.bounds_min[2] - 0.002;
    let draw_ground = renderer.ground_plane_enabled && cam_pos.z >= ground_z_m;

    let tiles_x = w.div_ceil(TILE_SIZE);
    let tiles_y = h.div_ceil(TILE_SIZE);
    let tile_count = tiles_x * tiles_y;

    let mut opaque_bins: Vec<Vec<u32>> = vec![Vec::new(); tile_count];
    let mut trans_bins: Vec<Vec<u32>> = vec![Vec::new(); tile_count];
    let mut opaque_tris: Vec<ProjectedTri> = Vec::new();
    let mut trans_tris: Vec<ProjectedTri> = Vec::new();
    let mut part_metas: Vec<SwPartMeta<'_>> = Vec::new();
    let mut point_lights: Vec<GpuPointLight> = Vec::new();

    let dusk = renderer.effective_dusk_factor();
    let eff_light_boost = renderer.interior_light_boost.clamp(0.0, 4.0) * (1.0 + 1.4 * dusk);
    let exposure_gain = 2.0_f32.powf(renderer.exposure_ev.clamp(-4.0, 4.0));
    let tone_mapper_idx = renderer.tone_mapper_index();
    let crease_strength = renderer.crease_strength.clamp(0.0, 1.0);
    let shadow_map = if let Some(ref mesh) = renderer.scene_mesh {
        if renderer.interior_lights_enabled && style != RenderStyle::Sketch {
            let mut lights: Vec<GpuPointLight> = extract_point_lights(mesh)
                .into_iter()
                .filter(|l| {
                    is_part_visible(
                        &l.level_id,
                        l.is_roof_or_ceiling,
                        l.z_min_m,
                        l.z_max_m,
                        &filter,
                    )
                })
                .map(|mut l| {
                    l.color *= eff_light_boost;
                    l
                })
                .collect();
            lights.sort_by(|a, b| {
                a.pos
                    .distance_squared(cam_pos)
                    .total_cmp(&b.pos.distance_squared(cam_pos))
            });
            lights.truncate(MAX_POINT_LIGHTS);
            point_lights = lights;
        }

        let sm = shadows.then(|| {
            let light_vp = compute_light_vp(renderer.bounds_min, renderer.bounds_max, sun_dir);
            build_shadow_map(renderer, mesh, &filter, light_vp, is_ghost_shell)
        });

        let textures = renderer.registered_textures();
        let w_f = w as f32;
        let h_f = h as f32;
        let max_tx = (tiles_x - 1) as i32;
        let max_ty = (tiles_y - 1) as i32;

        for part in &mesh.parts {
            if part.vertices.is_empty() || part.indices.is_empty() {
                continue;
            }
            if !is_part_visible(
                &part.level_id,
                part.is_roof_or_ceiling,
                part.z_min_m,
                part.z_max_m,
                &filter,
            ) {
                continue;
            }
            let is_ghost = (is_xray && part.is_wall)
                || (is_ghost_shell && (part.is_wall || part.is_roof_or_ceiling));
            let is_glass = part.material.transparent || part.material.style == MaterialStyle::Glass;
            let is_trans = is_ghost || is_glass;
            let alpha_ovr = if is_ghost_shell && (part.is_wall || part.is_roof_or_ceiling) {
                0.22
            } else if is_xray && part.is_wall {
                0.25
            } else {
                1.0
            };

            let model_mat = renderer.part_model_matrix(&part.entity_id);
            let has_model = model_mat != Mat4::IDENTITY;
            let highlight_mode = renderer.part_highlight_mode_ids(&part.entity_id, &part.sub_part);

            let albedo_tex = part
                .material
                .albedo_texture
                .as_deref()
                .and_then(|id| textures.get(id));
            let rough_tex = part
                .material
                .roughness_texture
                .as_deref()
                .and_then(|id| textures.get(id));

            let part_idx = part_metas.len() as u32;
            part_metas.push(SwPartMeta {
                material: &part.material,
                highlight_mode,
                is_glass,
                base_rgb: Vec3::new(
                    part.material.base_color[0],
                    part.material.base_color[1],
                    part.material.base_color[2],
                ),
                emission: Vec3::from_array(part.material.emission),
                albedo_tex,
                rough_tex,
            });

            let mvp = if has_model { vp * model_mat } else { vp };
            let tri_iter = part.indices.as_chunks::<3>().0.iter();
            for tri in tri_iter {
                let (Some(va), Some(vb), Some(vc)) = (
                    part.vertices.get(tri[0] as usize),
                    part.vertices.get(tri[1] as usize),
                    part.vertices.get(tri[2] as usize),
                ) else {
                    continue;
                };
                let cv0 = make_clip_vertex(va, &mvp, &model_mat, has_model);
                let cv1 = make_clip_vertex(vb, &mvp, &model_mat, has_model);
                let cv2 = make_clip_vertex(vc, &mvp, &model_mat, has_model);

                let mut sec_clipped = [cv0; 4];
                let n_sec = if let Some(plane) = filter.section_plane.filter(|p| p.enabled) {
                    clip_section_plane(
                        &[cv0, cv1, cv2],
                        plane.normal,
                        plane.offset_m,
                        &mut sec_clipped,
                    )
                } else {
                    sec_clipped[0] = cv0;
                    sec_clipped[1] = cv1;
                    sec_clipped[2] = cv2;
                    3
                };
                if n_sec < 3 {
                    continue;
                }
                let sec_fan: [(usize, usize, usize); 2] = [(0, 1, 2), (0, 2, 3)];
                let sec_count = if n_sec == 4 { 2 } else { 1 };
                for &(si0, si1, si2) in &sec_fan[..sec_count] {
                    let sv0 = sec_clipped[si0];
                    let sv1 = sec_clipped[si1];
                    let sv2 = sec_clipped[si2];
                    if trivially_rejected(sv0.clip, sv1.clip, sv2.clip) {
                        continue;
                    }

                    let mut clipped = [sv0; 4];
                    let n_verts = clip_near_plane(sv0, sv1, sv2, &mut clipped);
                    if n_verts < 3 {
                        continue;
                    }

                    let fan_tris: [(usize, usize, usize); 2] = [(0, 1, 2), (0, 2, 3)];
                    let fan_count = if n_verts == 4 { 2 } else { 1 };
                    for &(i0, i1, i2) in &fan_tris[..fan_count] {
                        let Some(proj_tri) = project_triangle(
                            clipped[i0],
                            clipped[i1],
                            clipped[i2],
                            w_f,
                            h_f,
                            part_idx,
                            alpha_ovr,
                        ) else {
                            continue;
                        };

                        let min_x = proj_tri.v0.sx.min(proj_tri.v1.sx).min(proj_tri.v2.sx);
                        let max_x = proj_tri.v0.sx.max(proj_tri.v1.sx).max(proj_tri.v2.sx);
                        let min_y = proj_tri.v0.sy.min(proj_tri.v1.sy).min(proj_tri.v2.sy);
                        let max_y = proj_tri.v0.sy.max(proj_tri.v1.sy).max(proj_tri.v2.sy);
                        if max_x < 0.0 || min_x >= w_f || max_y < 0.0 || min_y >= h_f {
                            continue;
                        }
                        let tx0 = ((min_x.max(0.0) as i32) / TILE_SIZE as i32).clamp(0, max_tx);
                        let tx1 =
                            ((max_x.min(w_f - 1.0) as i32) / TILE_SIZE as i32).clamp(0, max_tx);
                        let ty0 = ((min_y.max(0.0) as i32) / TILE_SIZE as i32).clamp(0, max_ty);
                        let ty1 =
                            ((max_y.min(h_f - 1.0) as i32) / TILE_SIZE as i32).clamp(0, max_ty);

                        if is_trans {
                            let idx = trans_tris.len() as u32;
                            trans_tris.push(proj_tri);
                            for ty in ty0..=ty1 {
                                let row_off = ty as usize * tiles_x;
                                for tx in tx0..=tx1 {
                                    trans_bins[row_off + tx as usize].push(idx);
                                }
                            }
                        } else {
                            let idx = opaque_tris.len() as u32;
                            opaque_tris.push(proj_tri);
                            for ty in ty0..=ty1 {
                                let row_off = ty as usize * tiles_x;
                                for tx in tx0..=tx1 {
                                    opaque_bins[row_off + tx as usize].push(idx);
                                }
                            }
                        }
                    }
                }
            }
        }
        sm
    } else {
        None
    };

    let textures = renderer.registered_textures();
    let grass_albedo = textures.get("builtin/grass/albedo");
    let use_edge_ink = style != RenderStyle::XRay;

    let mut rgba = vec![255u8; w * h * 4];
    let tile_rows_chunks: Vec<&mut [u8]> = rgba.chunks_mut(w * 4 * TILE_SIZE).collect();

    let ctx = ShadeContext {
        w,
        h,
        vp,
        inv_vp,
        cam_pos,
        sun_dir,
        style,
        style_int,
        draw_ground,
        ground_z_m,
        grass_albedo,
        shadow_map: shadow_map.as_ref(),
        point_lights: &point_lights,
        part_metas: &part_metas,
        opaque_tris: &opaque_tris,
        trans_tris: &trans_tris,
        use_edge_ink,
        dusk_factor: dusk,
        exposure_gain,
        tone_mapper_idx,
        crease_strength,
    };

    tile_rows_chunks
        .into_par_iter()
        .enumerate()
        .for_each(|(ty, row_slice)| {
            let y0 = ty * TILE_SIZE;
            let tile_h = (h - y0).min(TILE_SIZE);
            let mut color = [Vec3::ZERO; TILE_PIXELS];
            let mut depth = [1.0f32; TILE_PIXELS];
            let mut normals = [Vec3::ZERO; TILE_PIXELS];
            // 0 = sky, 1 = ground, 2 = opaque geometry
            let mut kind = [0u8; TILE_PIXELS];

            for tx in 0..tiles_x {
                let x0 = tx * TILE_SIZE;
                let tile_w = (w - x0).min(TILE_SIZE);
                let bin_idx = ty * tiles_x + tx;

                // 1. Sky & Ground backdrop
                render_tile_backdrop(
                    &ctx,
                    x0,
                    y0,
                    tile_w,
                    tile_h,
                    &mut color,
                    &mut depth,
                    &mut normals,
                    &mut kind,
                );

                // 2. Opaque triangles
                for &tri_idx in &opaque_bins[bin_idx] {
                    let tri = &ctx.opaque_tris[tri_idx as usize];
                    let meta = &ctx.part_metas[tri.part_idx as usize];
                    rasterize_opaque_tri(
                        &ctx,
                        tri,
                        meta,
                        x0,
                        y0,
                        tile_w,
                        tile_h,
                        &mut color,
                        &mut depth,
                        &mut normals,
                        &mut kind,
                    );
                }

                // 3. Crease silhouette ink (Sketch/Blueprint strong, Clay medium, Textured subtle)
                if ctx.use_edge_ink {
                    apply_tile_edge_ink(&ctx, tile_w, tile_h, &mut color, &depth, &normals, &kind);
                }

                // 4. Transparent glass / X-Ray walls / Ghost Shell
                for &tri_idx in &trans_bins[bin_idx] {
                    let tri = &ctx.trans_tris[tri_idx as usize];
                    let meta = &ctx.part_metas[tri.part_idx as usize];
                    rasterize_transparent_tri(
                        &ctx, tri, meta, x0, y0, tile_w, tile_h, &mut color, &depth,
                    );
                }

                // 5. Exposure + ACES/AgX/Reinhard tone mapping and write RGBA8 rows
                for ly in 0..tile_h {
                    let dst_row = ly * w * 4 + x0 * 4;
                    let src_row = ly * TILE_SIZE;
                    for lx in 0..tile_w {
                        let c = color[src_row + lx];
                        let mapped = tone_map_sw(c, ctx.exposure_gain, ctx.tone_mapper_idx);
                        let p = dst_row + lx * 4;
                        row_slice[p] = (mapped.x * 255.0 + 0.5) as u8;
                        row_slice[p + 1] = (mapped.y * 255.0 + 0.5) as u8;
                        row_slice[p + 2] = (mapped.z * 255.0 + 0.5) as u8;
                        row_slice[p + 3] = 255;
                    }
                }
            }
        });

    Ok(OffscreenImage {
        width: w as u32,
        height: h as u32,
        rgba,
    })
}

struct ShadeContext<'a> {
    w: usize,
    h: usize,
    vp: Mat4,
    inv_vp: Mat4,
    cam_pos: Vec3,
    sun_dir: Vec3,
    style: RenderStyle,
    style_int: i32,
    draw_ground: bool,
    ground_z_m: f32,
    grass_albedo: Option<&'a TexturePayload>,
    shadow_map: Option<&'a ShadowMap>,
    point_lights: &'a [GpuPointLight],
    part_metas: &'a [SwPartMeta<'a>],
    opaque_tris: &'a [ProjectedTri],
    trans_tris: &'a [ProjectedTri],
    use_edge_ink: bool,
    dusk_factor: f32,
    exposure_gain: f32,
    tone_mapper_idx: i32,
    crease_strength: f32,
}

#[inline]
fn sky_palette_sw(sun_dir: Vec3, style: RenderStyle) -> (Vec3, Vec3, Vec3) {
    if style == RenderStyle::Sketch {
        return (
            Vec3::new(0.11, 0.22, 0.38),
            Vec3::new(0.16, 0.31, 0.50),
            Vec3::new(0.55, 0.72, 0.95),
        );
    }
    let sz = sun_dir.z;
    let golden = smoothstep(0.36, 0.06, sz) * smoothstep(-0.14, 0.02, sz);
    let night = smoothstep(0.06, -0.14, sz);
    let zenith = Vec3::new(0.38, 0.61, 0.88)
        .lerp(Vec3::new(0.24, 0.36, 0.62), golden)
        .lerp(Vec3::new(0.03, 0.05, 0.12), night);
    let horizon = Vec3::new(0.86, 0.89, 0.93)
        .lerp(Vec3::new(0.98, 0.62, 0.38), golden)
        .lerp(Vec3::new(0.09, 0.13, 0.24), night);
    let sun_col = Vec3::new(1.0, 0.95, 0.84)
        .lerp(Vec3::new(1.0, 0.56, 0.28), golden)
        .lerp(Vec3::new(0.28, 0.36, 0.55), night);
    (zenith, horizon, sun_col)
}

#[inline]
fn tone_map_sw(rgb: Vec3, exposure_gain: f32, mapper_idx: i32) -> Vec3 {
    let clean = rgb.max(Vec3::ZERO);
    let gain = 1.38 * exposure_gain;
    let lin = Vec3::new(clean.x.powf(2.2), clean.y.powf(2.2), clean.z.powf(2.2)) * gain;
    let mapped = match mapper_idx {
        1 => {
            const MIN_EV: f32 = -12.47393;
            const MAX_EV: f32 = 4.026069;
            let inset = glam::Mat3::from_cols(
                Vec3::new(0.842479, 0.0423282, 0.0423757),
                Vec3::new(0.0784336, 0.878469, 0.0784336),
                Vec3::new(0.0792237, 0.0791661, 0.879143),
            );
            let outset = glam::Mat3::from_cols(
                Vec3::new(1.19688, -0.0528969, -0.0529716),
                Vec3::new(-0.0980209, 1.1519, -0.0980435),
                Vec3::new(-0.0990297, -0.0989612, 1.15107),
            );
            let val = (inset * lin).max(Vec3::splat(1e-10));
            let x = Vec3::new(
                (val.x.log2() - MIN_EV) / (MAX_EV - MIN_EV),
                (val.y.log2() - MIN_EV) / (MAX_EV - MIN_EV),
                (val.z.log2() - MIN_EV) / (MAX_EV - MIN_EV),
            )
            .clamp(Vec3::ZERO, Vec3::ONE);
            let x2 = x * x;
            let x4 = x2 * x2;
            let curved = (15.5 * x4 * x2 - 40.14 * x4 * x + 31.96 * x4 - 6.868 * x2 * x
                + 0.4298 * x2
                + 0.1191 * x
                - Vec3::splat(0.00232))
            .clamp(Vec3::ZERO, Vec3::ONE);
            let enc = (outset * curved).clamp(Vec3::ZERO, Vec3::ONE);
            Vec3::new(enc.x.powf(2.2), enc.y.powf(2.2), enc.z.powf(2.2))
        }
        2 => (lin / (Vec3::ONE + lin)).clamp(Vec3::ZERO, Vec3::ONE),
        _ => {
            let m_in = glam::Mat3::from_cols(
                Vec3::new(0.59719, 0.07600, 0.02840),
                Vec3::new(0.35458, 0.90834, 0.13383),
                Vec3::new(0.04823, 0.01566, 0.83777),
            );
            let m_out = glam::Mat3::from_cols(
                Vec3::new(1.60475, -0.10208, -0.00327),
                Vec3::new(-0.53108, 1.10813, -0.07276),
                Vec3::new(-0.07367, -0.00605, 1.07602),
            );
            let v = m_in * lin;
            let a = v * (v + Vec3::splat(0.0245786)) - Vec3::splat(0.0000905);
            let b = v * (0.983729 * v + Vec3::splat(0.432951)) + Vec3::splat(0.238081);
            (m_out * (a / b)).clamp(Vec3::ZERO, Vec3::ONE)
        }
    };
    let clamped = mapped.clamp(Vec3::ZERO, Vec3::ONE);
    Vec3::new(
        clamped.x.powf(1.0 / 2.2),
        clamped.y.powf(1.0 / 2.2),
        clamped.z.powf(1.0 / 2.2),
    )
}

#[inline]
fn make_clip_vertex(
    v: &estisketch_3d_core::Vertex,
    mvp: &Mat4,
    model_mat: &Mat4,
    has_model: bool,
) -> ClipVertex {
    let pos = Vec3::from_array(v.pos);
    let n = Vec3::from_array(v.normal);
    let (world_pos, normal) = if has_model {
        (
            model_mat.transform_point3(pos),
            model_mat.transform_vector3(n).normalize_or_zero(),
        )
    } else {
        (pos, n)
    };
    ClipVertex {
        clip: *mvp * pos.extend(1.0),
        world_pos,
        normal,
        uv: Vec2::from_array(v.uv),
    }
}

#[inline]
fn trivially_rejected(a: Vec4, b: Vec4, c: Vec4) -> bool {
    (a.x < -a.w && b.x < -b.w && c.x < -c.w)
        || (a.x > a.w && b.x > b.w && c.x > c.w)
        || (a.y < -a.w && b.y < -b.w && c.y < -c.w)
        || (a.y > a.w && b.y > b.w && c.y > c.w)
        || (a.z < -a.w && b.z < -b.w && c.z < -c.w)
        || (a.z > a.w && b.z > b.w && c.z > c.w)
}

/// Clip a triangle against the section half-space `dot(normal, world_pos) - offset_m <= 0`.
fn clip_section_plane(
    input: &[ClipVertex; 3],
    normal: [f32; 3],
    offset_m: f32,
    out: &mut [ClipVertex; 4],
) -> usize {
    let n = Vec3::from_array(normal);
    let dists = [
        n.dot(input[0].world_pos) - offset_m,
        n.dot(input[1].world_pos) - offset_m,
        n.dot(input[2].world_pos) - offset_m,
    ];
    if dists[0] <= 0.0 && dists[1] <= 0.0 && dists[2] <= 0.0 {
        out[0] = input[0];
        out[1] = input[1];
        out[2] = input[2];
        return 3;
    }
    if dists[0] > 0.0 && dists[1] > 0.0 && dists[2] > 0.0 {
        return 0;
    }
    let mut count = 0usize;
    let mut prev = input[2];
    let mut prev_d = dists[2];
    for i in 0..3 {
        let curr = input[i];
        let curr_d = dists[i];
        let prev_in = prev_d <= 0.0;
        let curr_in = curr_d <= 0.0;
        if curr_in != prev_in {
            let denom = prev_d - curr_d;
            let t = if denom.abs() > 1e-6 {
                (prev_d / denom).clamp(0.0, 1.0)
            } else {
                0.0
            };
            if count < 4 {
                out[count] = prev.lerp(curr, t);
                count += 1;
            }
        }
        if curr_in && count < 4 {
            out[count] = curr;
            count += 1;
        }
        prev = curr;
        prev_d = curr_d;
    }
    count
}

/// Clip a triangle against the OpenGL near plane `z + w >= 0`.
fn clip_near_plane(
    v0: ClipVertex,
    v1: ClipVertex,
    v2: ClipVertex,
    out: &mut [ClipVertex; 4],
) -> usize {
    let input = [v0, v1, v2];
    let dists = [
        v0.clip.z + v0.clip.w,
        v1.clip.z + v1.clip.w,
        v2.clip.z + v2.clip.w,
    ];
    if dists[0] >= 0.0 && dists[1] >= 0.0 && dists[2] >= 0.0 {
        out[0] = v0;
        out[1] = v1;
        out[2] = v2;
        return 3;
    }
    let mut count = 0usize;
    let mut prev = input[2];
    let mut prev_d = dists[2];
    for i in 0..3 {
        let curr = input[i];
        let curr_d = dists[i];
        let prev_in = prev_d >= 0.0;
        let curr_in = curr_d >= 0.0;
        if curr_in != prev_in {
            let denom = prev_d - curr_d;
            let t = if denom.abs() > 1e-6 {
                (prev_d / denom).clamp(0.0, 1.0)
            } else {
                0.0
            };
            if count < 4 {
                out[count] = prev.lerp(curr, t);
                count += 1;
            }
        }
        if curr_in && count < 4 {
            out[count] = curr;
            count += 1;
        }
        prev = curr;
        prev_d = curr_d;
    }
    count
}

#[inline]
fn to_screen_vertex(cv: ClipVertex, w_f: f32, h_f: f32) -> Option<ScreenVertex> {
    if !cv.clip.w.is_finite() || cv.clip.w <= 1e-5 {
        return None;
    }
    let inv_w = 1.0 / cv.clip.w;
    let ndc_x = cv.clip.x * inv_w;
    let ndc_y = cv.clip.y * inv_w;
    let ndc_z = cv.clip.z * inv_w;
    Some(ScreenVertex {
        sx: (ndc_x * 0.5 + 0.5) * w_f,
        sy: (0.5 - ndc_y * 0.5) * h_f,
        depth: ndc_z * 0.5 + 0.5,
        inv_w,
        world_pos_ow: cv.world_pos * inv_w,
        normal_ow: cv.normal * inv_w,
        uv_ow: cv.uv * inv_w,
    })
}

#[inline]
fn edge_fn(ax: f32, ay: f32, bx: f32, by: f32, px: f32, py: f32) -> f32 {
    (bx - ax) * (py - ay) - (by - ay) * (px - ax)
}

fn project_triangle(
    c0: ClipVertex,
    c1: ClipVertex,
    c2: ClipVertex,
    w_f: f32,
    h_f: f32,
    part_idx: u32,
    alpha_ovr: f32,
) -> Option<ProjectedTri> {
    let v0 = to_screen_vertex(c0, w_f, h_f)?;
    let mut v1 = to_screen_vertex(c1, w_f, h_f)?;
    let mut v2 = to_screen_vertex(c2, w_f, h_f)?;
    let mut area = edge_fn(v0.sx, v0.sy, v1.sx, v1.sy, v2.sx, v2.sy);
    if area.abs() < 1e-4 {
        return None;
    }
    if area < 0.0 {
        std::mem::swap(&mut v1, &mut v2);
        area = -area;
    }
    Some(ProjectedTri {
        v0,
        v1,
        v2,
        inv_area: 1.0 / area,
        part_idx,
        alpha_ovr,
    })
}

fn build_shadow_map(
    renderer: &GlRenderer,
    mesh: &estisketch_3d_core::BuiltSceneMesh,
    filter: &PickFilter,
    light_vp: Mat4,
    is_ghost_shell: bool,
) -> ShadowMap {
    let mut depths = vec![1.0f32; SHADOW_SIZE * SHADOW_SIZE];
    let size_f = SHADOW_SIZE as f32;
    let max_idx = (SHADOW_SIZE - 1) as i32;

    for part in &mesh.parts {
        let is_ghost_skip = is_ghost_shell && (part.is_wall || part.is_roof_or_ceiling);
        if part.material.transparent
            || is_ghost_skip
            || !is_part_visible(
                &part.level_id,
                part.is_roof_or_ceiling,
                part.z_min_m,
                part.z_max_m,
                filter,
            )
        {
            continue;
        }
        let model_mat = renderer.part_model_matrix(&part.entity_id);
        let has_model = model_mat != Mat4::IDENTITY;
        let lmvp = if has_model {
            light_vp * model_mat
        } else {
            light_vp
        };
        let active_sec = filter.section_plane.filter(|p| p.enabled);
        for tri in part.indices.as_chunks::<3>().0 {
            let (Some(va), Some(vb), Some(vc)) = (
                part.vertices.get(tri[0] as usize),
                part.vertices.get(tri[1] as usize),
                part.vertices.get(tri[2] as usize),
            ) else {
                continue;
            };
            let cv0 = make_clip_vertex(va, &lmvp, &model_mat, has_model);
            let cv1 = make_clip_vertex(vb, &lmvp, &model_mat, has_model);
            let cv2 = make_clip_vertex(vc, &lmvp, &model_mat, has_model);
            let mut sec_clipped = [cv0; 4];
            let n_sec = if let Some(plane) = active_sec {
                clip_section_plane(
                    &[cv0, cv1, cv2],
                    plane.normal,
                    plane.offset_m,
                    &mut sec_clipped,
                )
            } else {
                sec_clipped[0] = cv0;
                sec_clipped[1] = cv1;
                sec_clipped[2] = cv2;
                3
            };
            if n_sec < 3 {
                continue;
            }
            let sec_fan: [(usize, usize, usize); 2] = [(0, 1, 2), (0, 2, 3)];
            let sec_count = if n_sec == 4 { 2 } else { 1 };
            for &(si0, si1, si2) in &sec_fan[..sec_count] {
                let p0 = sec_clipped[si0].clip;
                let p1 = sec_clipped[si1].clip;
                let p2 = sec_clipped[si2].clip;
                if p0.w <= 1e-5 || p1.w <= 1e-5 || p2.w <= 1e-5 {
                    continue;
                }
                let s0 = p0.truncate() / p0.w;
                let s1 = p1.truncate() / p1.w;
                let s2 = p2.truncate() / p2.w;
                let x0 = (s0.x * 0.5 + 0.5) * size_f;
                let y0 = (s0.y * 0.5 + 0.5) * size_f;
                let z0 = s0.z * 0.5 + 0.5;
                let mut x1 = (s1.x * 0.5 + 0.5) * size_f;
                let mut y1 = (s1.y * 0.5 + 0.5) * size_f;
                let mut z1 = s1.z * 0.5 + 0.5;
                let mut x2 = (s2.x * 0.5 + 0.5) * size_f;
                let mut y2 = (s2.y * 0.5 + 0.5) * size_f;
                let mut z2 = s2.z * 0.5 + 0.5;

                let mut area = edge_fn(x0, y0, x1, y1, x2, y2);
                if area.abs() < 1e-4 {
                    continue;
                }
                if area < 0.0 {
                    std::mem::swap(&mut x1, &mut x2);
                    std::mem::swap(&mut y1, &mut y2);
                    std::mem::swap(&mut z1, &mut z2);
                    area = -area;
                }
                let inv_area = 1.0 / area;
                let bx0 = (x0.min(x1).min(x2).floor() as i32).clamp(0, max_idx);
                let bx1 = (x0.max(x1).max(x2).ceil() as i32).clamp(0, max_idx);
                let by0 = (y0.min(y1).min(y2).floor() as i32).clamp(0, max_idx);
                let by1 = (y0.max(y1).max(y2).ceil() as i32).clamp(0, max_idx);

                for py in by0..=by1 {
                    let pfy = py as f32 + 0.5;
                    let row = py as usize * SHADOW_SIZE;
                    for px in bx0..=bx1 {
                        let pfx = px as f32 + 0.5;
                        let w0 = edge_fn(x1, y1, x2, y2, pfx, pfy);
                        let w1 = edge_fn(x2, y2, x0, y0, pfx, pfy);
                        let w2 = edge_fn(x0, y0, x1, y1, pfx, pfy);
                        if w0 >= 0.0 && w1 >= 0.0 && w2 >= 0.0 {
                            let d = (w0 * z0 + w1 * z1 + w2 * z2) * inv_area;
                            if (0.0..=1.0).contains(&d) && d < depths[row + px as usize] {
                                depths[row + px as usize] = d;
                            }
                        }
                    }
                }
            }
        }
    }

    ShadowMap {
        size: SHADOW_SIZE,
        light_vp,
        depths,
    }
}

#[allow(clippy::too_many_arguments)]
fn render_tile_backdrop(
    ctx: &ShadeContext<'_>,
    x0: usize,
    y0: usize,
    tile_w: usize,
    tile_h: usize,
    color: &mut [Vec3; TILE_PIXELS],
    depth: &mut [f32; TILE_PIXELS],
    normals: &mut [Vec3; TILE_PIXELS],
    kind: &mut [u8; TILE_PIXELS],
) {
    let w_f = ctx.w as f32;
    let h_f = ctx.h as f32;
    let (zenith, horizon, sun_col) = sky_palette_sw(ctx.sun_dir, ctx.style);

    for ly in 0..tile_h {
        let py = y0 + ly;
        let ndc_y = 1.0 - ((py as f32 + 0.5) / h_f) * 2.0;
        let row = ly * TILE_SIZE;
        for lx in 0..tile_w {
            let px = x0 + lx;
            let ndc_x = ((px as f32 + 0.5) / w_f) * 2.0 - 1.0;

            let near_w = ctx.inv_vp * Vec4::new(ndc_x, ndc_y, -1.0, 1.0);
            let far_w = ctx.inv_vp * Vec4::new(ndc_x, ndc_y, 1.0, 1.0);
            let near_p = near_w.truncate() / near_w.w.max(1e-5);
            let far_p = far_w.truncate() / far_w.w.max(1e-5);
            let ray = (far_p - near_p).normalize_or_zero();
            let idx = row + lx;

            if ray.z >= -0.002 {
                let h_t = ray.z.clamp(0.0, 1.0);
                let mut col = horizon.lerp(zenith, h_t.powf(0.52));
                let sun_dot = ray.dot(ctx.sun_dir).max(0.0);
                let glow = (1.0 - smoothstep(0.08, 0.45, ctx.sun_dir.z))
                    * sun_dot.powf(8.0)
                    * 0.28
                    * (1.0 - ctx.dusk_factor * 0.5);
                let disc =
                    sun_dot.powf(96.0) * (0.65 - 0.57 * smoothstep(0.02, -0.08, ctx.sun_dir.z));
                col += sun_col * (disc + glow);
                color[idx] = col;
                depth[idx] = 1.0;
                normals[idx] = Vec3::ZERO;
                kind[idx] = 0;
            } else if ctx.draw_ground {
                let t = (ctx.ground_z_m - ctx.cam_pos.z) / ray.z;
                let hit = ctx.cam_pos + ray * t;
                let dx = (hit.x - ctx.cam_pos.x).abs();
                let dy = (hit.y - ctx.cam_pos.y).abs();
                if t > 0.0 && dx <= GROUND_HALF_EXTENT_M && dy <= GROUND_HALF_EXTENT_M {
                    let clip = ctx.vp * hit.extend(1.0);
                    let d = if clip.w > 1e-5 {
                        ((clip.z / clip.w) * 0.5 + 0.5).clamp(0.0, 0.9999)
                    } else {
                        0.9999
                    };
                    depth[idx] = d;
                    normals[idx] = Vec3::Z;
                    kind[idx] = 1;
                    color[idx] = shade_ground_pixel(ctx, hit, horizon);
                } else {
                    color[idx] = shade_horizon_ground(ctx, ray, horizon);
                    depth[idx] = 1.0;
                    normals[idx] = Vec3::ZERO;
                    kind[idx] = 0;
                }
            } else {
                color[idx] = shade_horizon_ground(ctx, ray, horizon);
                depth[idx] = 1.0;
                normals[idx] = Vec3::ZERO;
                kind[idx] = 0;
            }
        }
    }
}

#[inline]
fn shade_horizon_ground(ctx: &ShadeContext<'_>, ray: Vec3, horizon: Vec3) -> Vec3 {
    let t = -ctx.cam_pos.z / ray.z.min(-0.002);
    let hit_xy = ctx.cam_pos.truncate() + ray.truncate() * t.min(250.0);
    let base_g = if ctx.style == RenderStyle::Sketch {
        Vec3::new(0.14, 0.26, 0.43)
    } else if ctx.style == RenderStyle::Clay {
        Vec3::new(0.88, 0.87, 0.84)
    } else {
        Vec3::new(0.76, 0.78, 0.72)
    };
    let fade = (-(hit_xy - ctx.cam_pos.truncate()).length() * 0.025).exp();
    horizon.lerp(base_g, fade)
}

fn shade_ground_pixel(ctx: &ShadeContext<'_>, hit: Vec3, horizon: Vec3) -> Vec3 {
    let dist_xy = (hit.truncate() - ctx.cam_pos.truncate()).length();
    let fade = (-((dist_xy - 18.0).max(0.0)) * 0.025).exp();

    if ctx.style == RenderStyle::Sketch {
        let base_g = Vec3::new(0.14, 0.26, 0.43);
        let gx = ((hit.x - 0.5).fract().abs() - 0.5).abs();
        let gy = ((hit.y - 0.5).fract().abs() - 0.5).abs();
        let line = if gx < 0.035 || gy < 0.035 { 1.0 } else { 0.0 };
        let col = base_g.lerp(base_g * 0.84, line * 0.35 * fade);
        return horizon.lerp(col, fade);
    }

    let albedo = if ctx.style == RenderStyle::Clay {
        Vec3::new(0.88, 0.87, 0.84)
    } else {
        let uv1 = hit.truncate() * 0.5;
        let macro_tint = evaluate_ground_macro_modulation(hit.truncate());
        if let Some(tex) = ctx.grass_albedo {
            sample_texture_repeat(tex, uv1) * macro_tint
        } else {
            let (grass, _) = evaluate_procedural_srgb(
                Vec3::new(0.31, 0.43, 0.22),
                MaterialStyle::Grass,
                uv1.to_array(),
                hit,
                Vec3::Z,
                1.0,
                0.0,
            );
            grass * macro_tint
        }
    };

    let l = ctx.sun_dir;
    let ndotl = l.z.max(0.0);
    let shadow = ctx
        .shadow_map
        .map_or(0.0, |sm| sm.sample_pcf(hit, Vec3::Z, l));
    let sun_golden = smoothstep(0.36, 0.06, ctx.sun_dir.z) * smoothstep(-0.14, 0.02, ctx.sun_dir.z);
    let sun_night = smoothstep(0.06, -0.14, ctx.sun_dir.z);
    let sun_up = smoothstep(-0.04, 0.10, ctx.sun_dir.z);
    let sun_radiance = (Vec3::new(1.05, 0.99, 0.90) * 1.48)
        .lerp(Vec3::new(1.12, 0.66, 0.34) * 1.15, sun_golden)
        .lerp(Vec3::new(0.24, 0.32, 0.52) * 0.14, sun_night)
        * (0.18 + 0.82 * sun_up);
    let direct_lit = (albedo / PI) * ndotl * sun_radiance * (1.0 - shadow * 0.72);
    let hemi = Vec3::new(0.60, 0.65, 0.73);
    let lit = direct_lit + albedo * hemi * 0.76;
    horizon.lerp(lit, fade)
}

#[allow(clippy::too_many_arguments)]
fn rasterize_opaque_tri(
    ctx: &ShadeContext<'_>,
    tri: &ProjectedTri,
    meta: &SwPartMeta<'_>,
    x0: usize,
    y0: usize,
    tile_w: usize,
    tile_h: usize,
    color: &mut [Vec3; TILE_PIXELS],
    depth: &mut [f32; TILE_PIXELS],
    normals: &mut [Vec3; TILE_PIXELS],
    kind: &mut [u8; TILE_PIXELS],
) {
    let min_x = tri.v0.sx.min(tri.v1.sx).min(tri.v2.sx).floor() as i32;
    let max_x = tri.v0.sx.max(tri.v1.sx).max(tri.v2.sx).ceil() as i32;
    let min_y = tri.v0.sy.min(tri.v1.sy).min(tri.v2.sy).floor() as i32;
    let max_y = tri.v0.sy.max(tri.v1.sy).max(tri.v2.sy).ceil() as i32;

    let bx0 = min_x.max(x0 as i32) - x0 as i32;
    let bx1 = max_x.min((x0 + tile_w) as i32 - 1) - x0 as i32;
    let by0 = min_y.max(y0 as i32) - y0 as i32;
    let by1 = max_y.min((y0 + tile_h) as i32 - 1) - y0 as i32;
    if bx0 > bx1 || by0 > by1 {
        return;
    }

    let v0 = tri.v0;
    let v1 = tri.v1;
    let v2 = tri.v2;
    let inv_area = tri.inv_area;

    for ly in by0..=by1 {
        let pfy = (y0 + ly as usize) as f32 + 0.5;
        let row = ly as usize * TILE_SIZE;
        for lx in bx0..=bx1 {
            let pfx = (x0 + lx as usize) as f32 + 0.5;
            let w0 = edge_fn(v1.sx, v1.sy, v2.sx, v2.sy, pfx, pfy);
            let w1 = edge_fn(v2.sx, v2.sy, v0.sx, v0.sy, pfx, pfy);
            let w2 = edge_fn(v0.sx, v0.sy, v1.sx, v1.sy, pfx, pfy);
            if w0 < 0.0 || w1 < 0.0 || w2 < 0.0 {
                continue;
            }
            let b0 = w0 * inv_area;
            let b1 = w1 * inv_area;
            let b2 = w2 * inv_area;
            let d = b0 * v0.depth + b1 * v1.depth + b2 * v2.depth;
            let idx = row + lx as usize;
            if d < 0.0 || d >= depth[idx] {
                continue;
            }
            let inv_w = b0 * v0.inv_w + b1 * v1.inv_w + b2 * v2.inv_w;
            if inv_w <= 1e-6 {
                continue;
            }
            let w = 1.0 / inv_w;
            let world_pos =
                (v0.world_pos_ow * b0 + v1.world_pos_ow * b1 + v2.world_pos_ow * b2) * w;
            let interp_n = (v0.normal_ow * b0 + v1.normal_ow * b1 + v2.normal_ow * b2) * w;
            let uv = (v0.uv_ow * b0 + v1.uv_ow * b1 + v2.uv_ow * b2) * w;

            let mut n = interp_n.normalize_or_zero();
            if n == Vec3::ZERO {
                n = Vec3::Z;
            }
            let v = (ctx.cam_pos - world_pos).normalize_or_zero();
            if n.dot(v) < 0.0 {
                n = -n;
            }

            depth[idx] = d;
            normals[idx] = n;
            kind[idx] = 2;
            color[idx] = shade_opaque_pixel(ctx, meta, world_pos, n, v, uv);
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn rasterize_transparent_tri(
    ctx: &ShadeContext<'_>,
    tri: &ProjectedTri,
    meta: &SwPartMeta<'_>,
    x0: usize,
    y0: usize,
    tile_w: usize,
    tile_h: usize,
    color: &mut [Vec3; TILE_PIXELS],
    depth: &[f32; TILE_PIXELS],
) {
    let min_x = tri.v0.sx.min(tri.v1.sx).min(tri.v2.sx).floor() as i32;
    let max_x = tri.v0.sx.max(tri.v1.sx).max(tri.v2.sx).ceil() as i32;
    let min_y = tri.v0.sy.min(tri.v1.sy).min(tri.v2.sy).floor() as i32;
    let max_y = tri.v0.sy.max(tri.v1.sy).max(tri.v2.sy).ceil() as i32;

    let bx0 = min_x.max(x0 as i32) - x0 as i32;
    let bx1 = max_x.min((x0 + tile_w) as i32 - 1) - x0 as i32;
    let by0 = min_y.max(y0 as i32) - y0 as i32;
    let by1 = max_y.min((y0 + tile_h) as i32 - 1) - y0 as i32;
    if bx0 > bx1 || by0 > by1 {
        return;
    }

    let v0 = tri.v0;
    let v1 = tri.v1;
    let v2 = tri.v2;
    let inv_area = tri.inv_area;
    let base_alpha = if tri.alpha_ovr < 0.99 {
        tri.alpha_ovr
    } else if meta.is_glass {
        meta.material.base_color[3].clamp(0.15, 0.85)
    } else {
        meta.material.base_color[3]
    };

    for ly in by0..=by1 {
        let pfy = (y0 + ly as usize) as f32 + 0.5;
        let row = ly as usize * TILE_SIZE;
        for lx in bx0..=bx1 {
            let pfx = (x0 + lx as usize) as f32 + 0.5;
            let w0 = edge_fn(v1.sx, v1.sy, v2.sx, v2.sy, pfx, pfy);
            let w1 = edge_fn(v2.sx, v2.sy, v0.sx, v0.sy, pfx, pfy);
            let w2 = edge_fn(v0.sx, v0.sy, v1.sx, v1.sy, pfx, pfy);
            if w0 < 0.0 || w1 < 0.0 || w2 < 0.0 {
                continue;
            }
            let b0 = w0 * inv_area;
            let b1 = w1 * inv_area;
            let b2 = w2 * inv_area;
            let d = b0 * v0.depth + b1 * v1.depth + b2 * v2.depth;
            let idx = row + lx as usize;
            if d < 0.0 || d >= depth[idx] {
                continue;
            }
            let inv_w = b0 * v0.inv_w + b1 * v1.inv_w + b2 * v2.inv_w;
            if inv_w <= 1e-6 {
                continue;
            }
            let world_pos =
                (v0.world_pos_ow * b0 + v1.world_pos_ow * b1 + v2.world_pos_ow * b2) / inv_w;
            let interp_n = (v0.normal_ow * b0 + v1.normal_ow * b1 + v2.normal_ow * b2) / inv_w;
            let mut n = interp_n.normalize_or_zero();
            if n == Vec3::ZERO {
                n = Vec3::Z;
            }
            let v = (ctx.cam_pos - world_pos).normalize_or_zero();
            if n.dot(v) < 0.0 {
                n = -n;
            }
            let ndotv = n.dot(v).max(0.0);
            let rim = (1.0 - ndotv).powf(2.2);
            let fresnel = (1.0 - ndotv).powf(3.0);
            let refl = -v - 2.0 * (-v).dot(n) * n;
            let env = env_radiance(refl, ctx.sun_dir);
            let mut glass_col = meta.base_rgb.lerp(env, fresnel * 0.68);
            let h_vec = (ctx.sun_dir + v).normalize_or_zero();
            let spec = n.dot(h_vec).max(0.0).powf(96.0) * 0.72;
            glass_col += Vec3::splat(spec);
            if meta.highlight_mode == 2 {
                glass_col = glass_col.lerp(Vec3::new(0.98, 0.56, 0.14), 0.25 + 0.45 * rim);
            } else if meta.highlight_mode == 1 {
                glass_col = glass_col.lerp(Vec3::new(0.24, 0.62, 0.98), 0.18 + 0.32 * rim);
            }
            let alpha = (base_alpha + fresnel * 0.32).clamp(0.15, 0.86);
            color[idx] = color[idx].lerp(glass_col, alpha);
        }
    }
}

fn shade_opaque_pixel(
    ctx: &ShadeContext<'_>,
    meta: &SwPartMeta<'_>,
    world_pos: Vec3,
    n: Vec3,
    v: Vec3,
    uv: Vec2,
) -> Vec3 {
    let mat = meta.material;
    let scale = mat.pattern_scale.max(0.1);
    let rot_uv = rotate2d(uv, mat.pattern_rotation_deg) / scale;

    let (albedo, rough_mod) = if ctx.style_int == 1 {
        (Vec3::new(0.93, 0.91, 0.87), 0.0)
    } else if ctx.style_int == 2 {
        (Vec3::new(0.95, 0.97, 0.99), 0.0)
    } else if let Some(tex) = meta.albedo_tex {
        let sampled = sample_texture_repeat(tex, rot_uv);
        let col = if mat.albedo_texture_is_tinted {
            sampled * meta.base_rgb
        } else {
            sampled
        };
        (col, 0.0)
    } else {
        evaluate_procedural_srgb(
            meta.base_rgb,
            mat.style,
            uv.to_array(),
            world_pos,
            n,
            mat.pattern_scale,
            mat.pattern_rotation_deg,
        )
    };

    let mut roughness = (mat.roughness + rough_mod).clamp(0.06, 0.98);
    if ctx.style_int == 0 {
        if let Some(rtex) = meta.rough_tex {
            roughness = sample_texture_repeat(rtex, rot_uv).x.clamp(0.06, 0.98);
        }
    }
    let metallic = mat.metallic.clamp(0.0, 1.0);
    let l = ctx.sun_dir;
    let shadow = if ctx.style_int == 2 {
        0.0
    } else {
        ctx.shadow_map
            .map_or(0.0, |sm| sm.sample_pcf(world_pos, n, l))
    };

    let ndotl = n.dot(l).max(0.0);
    let ndotv = n.dot(v).max(1e-4);
    let f0 = Vec3::splat(0.04).lerp(albedo, metallic);
    let h_vec = (l + v).normalize_or_zero();
    let ndf = distribution_ggx(n, h_vec, roughness);
    let geom = geometry_smith(ndotv, ndotl, roughness);
    let fres = fresnel_schlick(h_vec.dot(v).max(0.0), f0);
    let spec = (ndf * geom * fres) / (4.0 * ndotv * ndotl.max(0.001)) * ndotl;
    let kd = (Vec3::ONE - fres) * (1.0 - metallic);
    let sun_golden = smoothstep(0.36, 0.06, ctx.sun_dir.z) * smoothstep(-0.14, 0.02, ctx.sun_dir.z);
    let sun_night = smoothstep(0.06, -0.14, ctx.sun_dir.z);
    let sun_up = smoothstep(-0.04, 0.10, ctx.sun_dir.z);
    let sun_radiance = (Vec3::new(1.05, 0.99, 0.90) * 1.48)
        .lerp(Vec3::new(1.12, 0.66, 0.34) * 1.15, sun_golden)
        .lerp(Vec3::new(0.24, 0.32, 0.52) * 0.14, sun_night)
        * (0.18 + 0.82 * sun_up);
    let direct_lit = (kd * (albedo / PI) * ndotl + spec) * sun_radiance * (1.0 - shadow * 0.72);

    let hemi = Vec3::new(0.33, 0.34, 0.38).lerp(Vec3::new(0.60, 0.65, 0.73), n.z * 0.5 + 0.5);
    let env_f = fresnel_schlick_roughness(ndotv, f0, roughness);
    let kd_env = (Vec3::ONE - env_f) * (1.0 - metallic);
    let refl = (-v - 2.0 * (-v).dot(n) * n)
        .lerp(n, roughness * roughness)
        .normalize_or_zero();
    let env_spec = env_radiance(refl, l) * env_f * (0.85 + (0.18 - 0.85) * roughness);
    let cloth_sheen = if mat.style == MaterialStyle::FabricWoven {
        (1.0 - ndotv).powf(3.0) * 0.10
    } else {
        0.0
    };
    let mut lit = direct_lit + kd_env * albedo * hemi * 0.76 + env_spec + albedo * cloth_sheen;

    if ctx.style_int != 2 && !ctx.point_lights.is_empty() {
        for pl in ctx.point_lights {
            let to_l = pl.pos - world_pos;
            let dist_sq = to_l.length_squared();
            let range = pl.range_m.max(0.25);
            if dist_sq >= range * range {
                continue;
            }
            let dist = dist_sq.max(1e-4).sqrt();
            let lp = to_l / dist;
            let ndotl_p = n.dot(lp).max(0.0);
            if ndotl_p <= 0.0 {
                continue;
            }
            let ratio = dist / range;
            let r2 = ratio * ratio;
            let win = (1.0 - r2 * r2).clamp(0.0, 1.0);
            let att = (win * win) / (dist_sq + 0.35);
            let kd_p = Vec3::splat(1.0 - metallic);
            lit += kd_p * (albedo / PI) * ndotl_p * pl.color * att;
        }
    }
    if ctx.style_int != 2 {
        lit += (meta.emission * 0.12).clamp(Vec3::ZERO, Vec3::splat(1.6));
    }

    if meta.highlight_mode == 2 {
        let rim = (1.0 - ndotv).powf(2.2);
        lit = lit.lerp(Vec3::new(0.98, 0.56, 0.14), 0.18 + 0.52 * rim);
    } else if meta.highlight_mode == 1 {
        let rim = (1.0 - ndotv).powf(2.2);
        lit = lit.lerp(Vec3::new(0.24, 0.62, 0.98), 0.12 + 0.35 * rim);
    }

    lit
}

fn apply_tile_edge_ink(
    ctx: &ShadeContext<'_>,
    tile_w: usize,
    tile_h: usize,
    color: &mut [Vec3; TILE_PIXELS],
    depth: &[f32; TILE_PIXELS],
    normals: &[Vec3; TILE_PIXELS],
    kind: &[u8; TILE_PIXELS],
) {
    let ink_strength = match ctx.style {
        RenderStyle::Sketch => 0.78,
        RenderStyle::Clay => 0.38,
        RenderStyle::XRay => 0.0,
        RenderStyle::Textured => ctx.crease_strength,
    };
    let ink_col = if ctx.style == RenderStyle::Sketch {
        Vec3::new(0.08, 0.18, 0.36)
    } else {
        Vec3::new(0.14, 0.13, 0.12)
    };
    let max_x = tile_w.saturating_sub(1);
    let max_y = tile_h.saturating_sub(1);

    for ly in 0..tile_h {
        let row = ly * TILE_SIZE;
        for lx in 0..tile_w {
            let idx = row + lx;
            if kind[idx] != 2 {
                continue;
            }
            let d_c = depth[idx];
            let nc = normals[idx];
            let mut norm_edge = 0.0f32;
            let mut depth_edge = 0.0f32;
            let denom = (1.0 - d_c).max(0.002);

            let nbrs = [
                (lx + usize::from(lx < max_x), ly),
                (lx.saturating_sub(1), ly),
                (lx, ly + usize::from(ly < max_y)),
                (lx, ly.saturating_sub(1)),
            ];
            for (nx, ny) in nbrs {
                if nx == lx && ny == ly {
                    continue;
                }
                let s_idx = ny * TILE_SIZE + nx;
                if kind[s_idx] != 0 {
                    norm_edge = norm_edge.max(1.0 - nc.dot(normals[s_idx]).max(0.0));
                } else {
                    norm_edge = norm_edge.max(0.8);
                }
                depth_edge = depth_edge.max((depth[s_idx] - d_c).abs() / denom);
            }
            let edge = (smoothstep(0.22, 0.68, norm_edge) * 0.85
                + smoothstep(0.035, 0.14, depth_edge))
            .clamp(0.0, 1.0);
            if edge > 0.01 {
                color[idx] = color[idx].lerp(ink_col, edge * ink_strength);
            }
        }
    }
}

#[inline]
fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[inline]
fn rotate2d(p: Vec2, deg: f32) -> Vec2 {
    let (s, c) = deg.to_radians().sin_cos();
    Vec2::new(c * p.x - s * p.y, s * p.x + c * p.y)
}

#[inline]
fn distribution_ggx(n: Vec3, h: Vec3, roughness: f32) -> f32 {
    let a = (roughness * roughness).max(0.002);
    let a2 = a * a;
    let ndoth = n.dot(h).max(0.0);
    let denom = ndoth * ndoth * (a2 - 1.0) + 1.0;
    a2 / (PI * denom * denom).max(1e-5)
}

#[inline]
fn geometry_schlick_ggx(ndotv: f32, roughness: f32) -> f32 {
    let r = roughness + 1.0;
    let k = (r * r) / 8.0;
    ndotv / (ndotv * (1.0 - k) + k).max(1e-5)
}

#[inline]
fn geometry_smith(ndotv: f32, ndotl: f32, roughness: f32) -> f32 {
    geometry_schlick_ggx(ndotv, roughness) * geometry_schlick_ggx(ndotl, roughness)
}

#[inline]
fn fresnel_schlick(cos_theta: f32, f0: Vec3) -> Vec3 {
    f0 + (Vec3::ONE - f0) * (1.0 - cos_theta).clamp(0.0, 1.0).powi(5)
}

#[inline]
fn fresnel_schlick_roughness(cos_theta: f32, f0: Vec3, roughness: f32) -> Vec3 {
    let max_r = Vec3::splat(1.0 - roughness).max(f0);
    f0 + (max_r - f0) * (1.0 - cos_theta).clamp(0.0, 1.0).powi(5)
}

#[inline]
fn env_radiance(r_dir: Vec3, sun_dir: Vec3) -> Vec3 {
    let sky_mix = (r_dir.z * 0.5 + 0.5).clamp(0.0, 1.0);
    let golden = smoothstep(0.36, 0.06, sun_dir.z) * smoothstep(-0.14, 0.02, sun_dir.z);
    let night = smoothstep(0.06, -0.14, sun_dir.z);
    let ground_col = Vec3::new(0.42, 0.41, 0.36).lerp(Vec3::new(0.11, 0.12, 0.16), night);
    let horizon_col = Vec3::new(0.84, 0.87, 0.90)
        .lerp(Vec3::new(0.98, 0.62, 0.38), golden)
        .lerp(Vec3::new(0.09, 0.13, 0.24), night);
    let zenith_col = Vec3::new(0.40, 0.62, 0.88)
        .lerp(Vec3::new(0.24, 0.36, 0.62), golden)
        .lerp(Vec3::new(0.03, 0.05, 0.12), night);
    let col = if r_dir.z >= 0.0 {
        horizon_col.lerp(zenith_col, r_dir.z.clamp(0.0, 1.0).powf(0.52))
    } else {
        ground_col.lerp(horizon_col, smoothstep(-0.35, 0.05, r_dir.z))
    };
    let glint_col = Vec3::new(1.0, 0.95, 0.85).lerp(Vec3::new(1.0, 0.56, 0.28), golden);
    let sun_glint = r_dir.dot(sun_dir).max(0.0).powf(32.0) * (0.62 - 0.54 * night);
    col * (0.82 + 0.26 * sky_mix) + glint_col * sun_glint
}

#[inline]
fn sample_texture_repeat(tex: &TexturePayload, uv: Vec2) -> Vec3 {
    let (tw, th, ref bytes) = *tex;
    if tw == 0 || th == 0 {
        return Vec3::ONE;
    }
    let u = uv.x.rem_euclid(1.0);
    let v = uv.y.rem_euclid(1.0);
    let fx = u * tw as f32 - 0.5;
    let fy = v * th as f32 - 0.5;
    let x0 = (fx.floor() as i64).rem_euclid(tw as i64) as usize;
    let y0 = (fy.floor() as i64).rem_euclid(th as i64) as usize;
    let x1 = (x0 + 1) % tw as usize;
    let y1 = (y0 + 1) % th as usize;
    let tx = fx - fx.floor();
    let ty = fy - fy.floor();

    let w = tw as usize;
    let fetch = |x: usize, y: usize| -> Vec3 {
        let i = (y * w + x) * 4;
        if i + 2 >= bytes.len() {
            return Vec3::ONE;
        }
        Vec3::new(
            bytes[i] as f32 / 255.0,
            bytes[i + 1] as f32 / 255.0,
            bytes[i + 2] as f32 / 255.0,
        )
    };
    let c00 = fetch(x0, y0);
    let c10 = fetch(x1, y0);
    let c01 = fetch(x0, y1);
    let c11 = fetch(x1, y1);
    c00.lerp(c10, tx).lerp(c01.lerp(c11, tx), ty)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::CameraMode;
    use estisketch_3d_core::mesh::{MeshBuilder, PartFlags};
    use estisketch_3d_core::{BuiltSceneMesh, LevelBounds, SunIR};

    fn make_test_renderer() -> GlRenderer {
        let mut wall_mb = MeshBuilder::new();
        wall_mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 1.2),
            0.25,
            Vec3::ZERO,
            Vec3::new(5.0, 0.2, 2.4),
        );
        let mut floor_mb = MeshBuilder::new();
        floor_mb.push_oriented_box(
            Vec3::new(0.0, 1.5, 0.0),
            0.0,
            Vec3::ZERO,
            Vec3::new(6.0, 4.0, 0.12),
        );
        let mut roof_mb = MeshBuilder::new();
        roof_mb.push_oriented_box(
            Vec3::new(0.0, 1.5, 2.8),
            0.0,
            Vec3::ZERO,
            Vec3::new(6.4, 4.4, 0.2),
        );
        let mut glass_mb = MeshBuilder::new();
        glass_mb.push_oriented_box(
            Vec3::new(0.0, -0.35, 1.2),
            0.25,
            Vec3::ZERO,
            Vec3::new(1.5, 0.05, 1.2),
        );

        let mut built = BuiltSceneMesh {
            parts: vec![
                wall_mb
                    .into_part(
                        "w_1",
                        "wall",
                        "lvl_0",
                        "LeftFace",
                        PartFlags {
                            is_roof_or_ceiling: false,
                            is_wall: true,
                        },
                        MaterialDef {
                            name: "Siding".into(),
                            base_color: [0.82, 0.72, 0.58, 1.0],
                            roughness: 0.72,
                            style: MaterialStyle::Siding,
                            ..MaterialDef::default()
                        },
                    )
                    .unwrap(),
                floor_mb
                    .into_part(
                        "r_1",
                        "room",
                        "lvl_0",
                        "Floor",
                        PartFlags {
                            is_roof_or_ceiling: false,
                            is_wall: false,
                        },
                        MaterialDef {
                            name: "Oak".into(),
                            base_color: [0.68, 0.50, 0.34, 1.0],
                            roughness: 0.55,
                            style: MaterialStyle::Wood,
                            ..MaterialDef::default()
                        },
                    )
                    .unwrap(),
                roof_mb
                    .into_part(
                        "rf_1",
                        "roof",
                        "lvl_0",
                        "RoofDeck",
                        PartFlags {
                            is_roof_or_ceiling: true,
                            is_wall: false,
                        },
                        MaterialDef {
                            name: "Shingles".into(),
                            base_color: [0.35, 0.36, 0.38, 1.0],
                            roughness: 0.85,
                            style: MaterialStyle::Shingle,
                            ..MaterialDef::default()
                        },
                    )
                    .unwrap(),
                glass_mb
                    .into_part(
                        "win_1",
                        "opening",
                        "lvl_0",
                        "Glass",
                        PartFlags {
                            is_roof_or_ceiling: false,
                            is_wall: false,
                        },
                        MaterialDef {
                            name: "Glass".into(),
                            base_color: [0.68, 0.84, 0.94, 0.38],
                            roughness: 0.08,
                            style: MaterialStyle::Glass,
                            transparent: true,
                            ..MaterialDef::default()
                        },
                    )
                    .unwrap(),
            ],
            levels: vec![LevelBounds {
                id: "lvl_0".into(),
                name: "Main".into(),
                elevation_m: 0.0,
                top_z_m: 2.9,
            }],
            ..BuiltSceneMesh::default()
        };
        built.recompute_bounds();

        let mut r = GlRenderer::new(160, 120);
        r.set_scene_mesh(built, SunIR::default(), true);
        r.auto_hide_roofs = false;
        r
    }

    fn pixel_diff(a: &[u8], b: &[u8]) -> usize {
        a.as_chunks::<4>()
            .0
            .iter()
            .zip(b.as_chunks::<4>().0.iter())
            .filter(|(pa, pb)| {
                (pa[0] as i32 - pb[0] as i32).abs()
                    + (pa[1] as i32 - pb[1] as i32).abs()
                    + (pa[2] as i32 - pb[2] as i32).abs()
                    > 6
            })
            .count()
    }

    #[test]
    fn software_render_produces_varied_non_blank_frame() {
        let r = make_test_renderer();
        let img = r.render_software_rgba(160, 120, true).unwrap();
        assert_eq!(img.width, 160);
        assert_eq!(img.height, 120);
        assert_eq!(img.rgba.len(), 160 * 120 * 4);
        let unique: std::collections::HashSet<[u8; 3]> = img
            .rgba
            .as_chunks::<4>()
            .0
            .iter()
            .step_by(16)
            .map(|p| [p[0], p[1], p[2]])
            .collect();
        assert!(
            unique.len() > 20,
            "expected varied shading, got {}",
            unique.len()
        );
    }

    #[test]
    fn software_render_styles_differ_and_shadow_toggle_changes_pixels() {
        let mut r = make_test_renderer();
        r.render_style = RenderStyle::Textured;
        let tex_on = r.render_software_rgba(160, 120, true).unwrap();
        let tex_off = r.render_software_rgba(160, 120, false).unwrap();
        assert!(pixel_diff(&tex_on.rgba, &tex_off.rgba) > 10);

        r.render_style = RenderStyle::Clay;
        let clay = r.render_software_rgba(160, 120, true).unwrap();
        r.render_style = RenderStyle::Sketch;
        let sketch = r.render_software_rgba(160, 120, true).unwrap();
        r.render_style = RenderStyle::XRay;
        let xray = r.render_software_rgba(160, 120, true).unwrap();

        assert!(pixel_diff(&tex_on.rgba, &clay.rgba) > 200);
        assert!(pixel_diff(&clay.rgba, &sketch.rgba) > 500);
        assert!(pixel_diff(&tex_on.rgba, &xray.rgba) > 100);
    }

    #[test]
    fn software_render_highlights_selection_and_applies_transform_preview() {
        let mut r = make_test_renderer();
        let base = r.render_software_rgba(160, 120, false).unwrap();

        r.selected_entity_ids = vec!["w_1".into()];
        let selected = r.render_software_rgba(160, 120, false).unwrap();
        assert!(pixel_diff(&base.rgba, &selected.rgba) > 50);

        r.selected_entity_ids.clear();
        r.set_transform_preview("w_1".into(), [0.0, 0.0, 1.2], [1.5, 0.0, 0.0], 0.5);
        let moved = r.render_software_rgba(160, 120, false).unwrap();
        assert!(pixel_diff(&base.rgba, &moved.rgba) > 100);
    }

    #[test]
    fn software_render_handles_walkthrough_near_plane_and_auto_hide_roofs() {
        let mut r = make_test_renderer();
        r.auto_hide_roofs = true;
        r.camera
            .set_preset(crate::CameraPreset::Top, r.bounds_min, r.bounds_max);
        let hidden = r.render_software_rgba(160, 120, false).unwrap();
        r.auto_hide_roofs = false;
        let shown = r.render_software_rgba(160, 120, false).unwrap();
        assert!(pixel_diff(&hidden.rgba, &shown.rgba) > 100);

        r.camera.set_mode(CameraMode::Walkthrough);
        r.camera.jump_to_point(0.0, -0.05, 0.0);
        let walk = r.render_software_rgba(160, 120, false).unwrap();
        assert_eq!(walk.rgba.len(), 160 * 120 * 4);
    }

    #[test]
    fn near_plane_clip_handles_straddling_and_behind_triangles() {
        let front = ClipVertex {
            clip: Vec4::new(0.0, 0.0, 0.0, 2.0),
            world_pos: Vec3::ZERO,
            normal: Vec3::Z,
            uv: Vec2::ZERO,
        };
        let back = ClipVertex {
            clip: Vec4::new(0.0, 0.0, -4.0, 1.0),
            world_pos: Vec3::X,
            normal: Vec3::Z,
            uv: Vec2::X,
        };
        let mut out = [front; 4];
        assert_eq!(clip_near_plane(back, back, back, &mut out), 0);
        assert_eq!(clip_near_plane(front, front, back, &mut out), 4);
        assert_eq!(clip_near_plane(front, back, back, &mut out), 3);
    }

    #[test]
    fn software_render_clips_geometry_with_section_plane() {
        let mut r = make_test_renderer();
        let full = r.render_software_rgba(160, 120, false).unwrap();

        let plane = estisketch_3d_core::SectionPlane::new([1.0, 0.0, 0.0], 0.0, true).unwrap();
        r.section_plane = Some(plane);
        let cut = r.render_software_rgba(160, 120, false).unwrap();
        assert!(pixel_diff(&full.rgba, &cut.rgba) > 100);

        let inside = ClipVertex {
            clip: Vec4::ZERO,
            world_pos: Vec3::new(-1.0, 0.0, 0.0),
            normal: Vec3::Z,
            uv: Vec2::ZERO,
        };
        let outside = ClipVertex {
            clip: Vec4::ZERO,
            world_pos: Vec3::new(1.0, 0.0, 0.0),
            normal: Vec3::Z,
            uv: Vec2::X,
        };
        let mut out = [inside; 4];
        assert_eq!(
            clip_section_plane(&[outside, outside, outside], [1.0, 0.0, 0.0], 0.0, &mut out),
            0
        );
        assert_eq!(
            clip_section_plane(&[inside, inside, outside], [1.0, 0.0, 0.0], 0.0, &mut out),
            4
        );
        assert_eq!(
            clip_section_plane(&[inside, outside, outside], [1.0, 0.0, 0.0], 0.0, &mut out),
            3
        );
    }

    #[test]
    fn software_render_reflects_exposure_dusk_and_two_point_perspective() {
        let mut r = make_test_renderer();
        let day = r.render_software_rgba(128, 96, false).unwrap();

        r.exposure_ev = 1.2;
        let bright = r.render_software_rgba(128, 96, false).unwrap();
        assert!(pixel_diff(&day.rgba, &bright.rgba) > 100);
        r.exposure_ev = 0.0;

        r.sun_angles_override = Some((200.0, -4.0));
        let dusk = r.render_software_rgba(128, 96, false).unwrap();
        assert!(pixel_diff(&day.rgba, &dusk.rgba) > 100);
        r.sun_angles_override = None;

        r.camera.two_point_perspective = true;
        let two_pt = r.render_software_rgba(128, 96, false).unwrap();
        assert!(pixel_diff(&day.rgba, &two_pt.rgba) > 100);
    }
}
