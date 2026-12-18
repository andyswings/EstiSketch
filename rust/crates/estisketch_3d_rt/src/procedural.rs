//! Procedural architectural surface patterns ported 1:1 from `estisketch_3d_gl`'s GLSL
//! shaders so CPU ray-traced renders reproduce siding, brick, shingle, tile, wood, stone,
//! fabric, marble, granite, and carpet surface variation.
//!
//! Coordinates and UVs are in **meters** (Z-up world space); rotations are in **degrees**.

use std::f32::consts::PI;

use estisketch_3d_core::MaterialStyle;
use glam::{Vec2, Vec3};

#[inline]
fn fract(x: f32) -> f32 {
    x - x.floor()
}

#[inline]
fn fract2(v: Vec2) -> Vec2 {
    Vec2::new(fract(v.x), fract(v.y))
}

#[inline]
fn glsl_mod(x: f32, y: f32) -> f32 {
    x.rem_euclid(y)
}

#[inline]
fn smoothstep(edge0: f32, edge1: f32, x: f32) -> f32 {
    let t = ((x - edge0) / (edge1 - edge0)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

#[inline]
fn step(edge: f32, x: f32) -> f32 {
    if x < edge {
        0.0
    } else {
        1.0
    }
}

#[inline]
fn hash21(p: Vec2) -> f32 {
    let mut q = fract2(p * Vec2::new(123.34, 456.21));
    q += Vec2::splat(q.dot(q + Vec2::splat(45.32)));
    fract(q.x * q.y)
}

#[inline]
fn value_noise(p: Vec2) -> f32 {
    let i = p.floor();
    let f = fract2(p);
    let u = f * f * (Vec2::splat(3.0) - 2.0 * f);
    let a = hash21(i);
    let b = hash21(i + Vec2::new(1.0, 0.0));
    let c = hash21(i + Vec2::new(0.0, 1.0));
    let d = hash21(i + Vec2::new(1.0, 1.0));
    let ab = a + (b - a) * u.x;
    let cd = c + (d - c) * u.x;
    ab + (cd - ab) * u.y
}

#[inline]
fn fbm2(mut p: Vec2) -> f32 {
    let mut v = 0.0f32;
    let mut a = 0.5f32;
    for _ in 0..4 {
        v += a * value_noise(p);
        p = p * 2.03 + Vec2::new(17.1, 31.7);
        a *= 0.5;
    }
    v
}

#[inline]
fn rotate2d(p: Vec2, deg: f32) -> Vec2 {
    let (s, c) = deg.to_radians().sin_cos();
    Vec2::new(c * p.x - s * p.y, s * p.x + c * p.y)
}

/// Evaluate procedural sRGB albedo modulation and roughness delta for `style`.
///
/// Arguments match `estisketch_3d_gl`'s `procedural_albedo` (`uv` in **meters**, `world_pos`
/// in **meters** Z-up, `normal` unit world normal, `pattern_scale` multiplier, and
/// `pattern_rotation_deg` in **degrees**). Returns `(modulated_srgb, rough_mod)`.
pub fn evaluate_procedural_srgb(
    base_srgb: Vec3,
    style: MaterialStyle,
    uv: [f32; 2],
    world_pos: Vec3,
    normal: Vec3,
    pattern_scale: f32,
    pattern_rotation_deg: f32,
) -> (Vec3, f32) {
    let base = base_srgb.max(Vec3::ZERO);
    let scale = pattern_scale.max(0.1);
    let p = rotate2d(Vec2::from_array(uv), pattern_rotation_deg) / scale;
    let mut rough_mod = 0.0f32;

    let col = match style {
        MaterialStyle::Wood => {
            let plank_w = 0.15;
            let row = (p.y / plank_w).floor();
            let px = fract((p.x + row * 0.37) * 0.85);
            let py = fract(p.y / plank_w);
            let seam =
                smoothstep(0.0, 0.03, py) * smoothstep(1.0, 0.97, py) * smoothstep(0.0, 0.015, px);
            let tint = 0.92 + 0.14 * hash21(Vec2::new(((p.x + row * 0.37) * 0.85).floor(), row));
            let grain =
                0.94 + 0.08 * (p.x * 28.0 + fbm2(Vec2::new(p.x * 4.0, p.y * 18.0)) * 4.2).sin();
            rough_mod = (1.0 - seam) * 0.12 - (grain - 0.98) * 0.15;
            base * tint * grain * (0.68 + 0.32 * seam)
        }
        MaterialStyle::Tile => {
            let g = fract2(p / 0.35);
            let gx = smoothstep(0.0, 0.04, g.x) * smoothstep(1.0, 0.96, g.x);
            let gy = smoothstep(0.0, 0.04, g.y) * smoothstep(1.0, 0.96, g.y);
            let tile_var = 0.95 + 0.08 * hash21((p / 0.35).floor());
            rough_mod = (1.0 - gx * gy) * 0.35;
            Vec3::new(0.76, 0.75, 0.72).lerp(base * tile_var, gx * gy)
        }
        MaterialStyle::Brick => {
            let bh = 0.075;
            let bw = 0.22;
            let row = (p.y / bh).floor();
            let xoff = glsl_mod(row, 2.0) * (bw * 0.5);
            let bx = fract((p.x + xoff) / bw);
            let by = fract(p.y / bh);
            let mortar = smoothstep(0.0, 0.08, bx) * smoothstep(0.0, 0.12, by);
            let shade = 0.86 + 0.24 * hash21(Vec2::new(((p.x + xoff) / bw).floor(), row));
            Vec3::new(0.78, 0.76, 0.72).lerp(base * shade, mortar)
        }
        MaterialStyle::Siding => {
            let course = fract(world_pos.z / (0.16 * scale));
            let shadow = 0.76 + (1.04 - 0.76) * smoothstep(0.0, 0.15, course);
            base * shadow
        }
        MaterialStyle::Stone => {
            let block = Vec2::new(
                (p.x * 2.2).floor(),
                ((p.y + world_pos.z * 0.6) * 3.8).floor(),
            );
            let var = 0.86 + 0.24 * hash21(block + Vec2::new(normal.x.abs(), normal.y.abs()) * 2.0);
            let fine = 0.92 + 0.14 * fbm2(p * 10.0);
            base * var * fine
        }
        MaterialStyle::Shingle => {
            let course_idx = (p.y * 3.5).floor();
            let course = fract(p.y * 3.5);
            let tab = fract(p.x * 1.4 + glsl_mod(course_idx, 2.0) * 0.5);
            let tab_seam = smoothstep(0.0, 0.03, tab) * smoothstep(1.0, 0.97, tab);
            let nval = 0.90 + 0.14 * hash21(Vec2::new((p.x * 1.4).floor(), course_idx));
            base * nval * (0.84 + 0.16 * smoothstep(0.0, 0.12, course)) * (0.88 + 0.12 * tab_seam)
        }
        MaterialStyle::Concrete => {
            let stipple =
                0.95 + 0.08 * hash21((p * 22.0).floor()) + 0.04 * hash21((p * 68.0).floor());
            let mottle = 0.94 + 0.10 * fbm2(p * 2.8);
            let slab_uv = fract2(p / 2.4);
            let joint = if normal.z.abs() > 0.7 {
                let jx = smoothstep(0.0, 0.008, slab_uv.x) * smoothstep(1.0, 0.992, slab_uv.x);
                let jy = smoothstep(0.0, 0.008, slab_uv.y) * smoothstep(1.0, 0.992, slab_uv.y);
                0.76 + 0.24 * (jx * jy)
            } else {
                1.0
            };
            base * stipple * mottle * joint
        }
        MaterialStyle::Herringbone => {
            let w = 0.1016;
            let hp = rotate2d(p, -45.0) / w;
            let ci = hp.floor();
            let cf = fract2(hp);
            let phase = glsl_mod(ci.x - ci.y, 8.0);
            let (pid, u_loc, v_loc, grain_coord) = if phase < 4.0 {
                (
                    Vec2::new(ci.x - phase, ci.y),
                    (phase + cf.x) * 0.25,
                    cf.y,
                    hp.y,
                )
            } else {
                (
                    Vec2::new(ci.x, ci.y - (7.0 - phase)),
                    ((7.0 - phase) + cf.y) * 0.25,
                    cf.x,
                    hp.x,
                )
            };
            let seam = smoothstep(0.0, 0.015, u_loc)
                * smoothstep(1.0, 0.985, u_loc)
                * smoothstep(0.0, 0.055, v_loc)
                * smoothstep(1.0, 0.945, v_loc);
            let tint =
                0.90 + 0.18 * hash21(pid + Vec2::new(if phase < 4.0 { 0.0 } else { 17.0 }, 3.0));
            let grain = 0.95 + 0.05 * ((u_loc * 16.0) + (grain_coord * 14.0).sin() * 1.4).sin();
            base * tint * grain * (0.66 + 0.34 * seam)
        }
        MaterialStyle::Chevron => {
            let col_w = 0.3048;
            let dy = 0.1016;
            let col = (p.x / col_w).floor();
            let lx = fract(p.x / col_w) * col_w;
            let even = glsl_mod(col, 2.0);
            let y_shear = if even < 0.5 {
                p.y - lx
            } else {
                p.y - (col_w - lx)
            };
            let row = (y_shear / dy).floor();
            let ly = fract(y_shear / dy);
            let col_seam = smoothstep(0.0, 0.018, lx / col_w) * smoothstep(1.0, 0.982, lx / col_w);
            let row_seam = smoothstep(0.0, 0.05, ly) * smoothstep(1.0, 0.95, ly);
            let tint = 0.90 + 0.16 * hash21(Vec2::new(col, row));
            let grain = 0.96 + 0.04 * ((p.x + y_shear) * 18.0 + (y_shear * 42.0).sin()).sin();
            base * tint * grain * (0.68 + 0.32 * (col_seam * row_seam))
        }
        MaterialStyle::TileOffsetHalf | MaterialStyle::TileOffsetThird => {
            let th = 0.3048;
            let tw = 0.6096;
            let row = (p.y / th).floor();
            let denom = if style == MaterialStyle::TileOffsetHalf {
                2.0
            } else {
                3.0
            };
            let xoff = glsl_mod(row, denom) * (tw / denom);
            let gx_val = fract((p.x + xoff) / tw);
            let gy_val = fract(p.y / th);
            let gx = smoothstep(0.0, 0.018, gx_val) * smoothstep(1.0, 0.982, gx_val);
            let gy = smoothstep(0.0, 0.036, gy_val) * smoothstep(1.0, 0.964, gy_val);
            let tile_var = 0.94 + 0.10 * hash21(Vec2::new(((p.x + xoff) / tw).floor(), row));
            Vec3::new(0.75, 0.74, 0.71).lerp(base * tile_var, gx * gy)
        }
        MaterialStyle::TileHex => {
            let a = 0.09;
            let r = Vec2::new(3.0 * a, 1.732_050_8 * a);
            let h = r * 0.5;
            let a_uv = Vec2::new(glsl_mod(p.x, r.x), glsl_mod(p.y, r.y)) - h;
            let b_uv = Vec2::new(glsl_mod(p.x - h.x, r.x), glsl_mod(p.y - h.y, r.y)) - h;
            let gv = if a_uv.length_squared() < b_uv.length_squared() {
                a_uv
            } else {
                b_uv
            };
            let id = ((p - gv) / h + Vec2::splat(0.5)).floor();
            let d_edge = gv.y.abs().max(gv.x.abs() * 0.866_025_4 + gv.y.abs() * 0.5);
            let hex_norm = d_edge / (0.866_025_4 * a);
            let tile_mask = 1.0 - smoothstep(0.91, 0.98, hex_norm);
            let tile_var = 0.94 + 0.10 * hash21(id);
            Vec3::new(0.74, 0.73, 0.70).lerp(base * tile_var, tile_mask)
        }
        MaterialStyle::TileBasketweave => {
            let block = 0.3048;
            let bi = (p / block).floor();
            let bf = fract2(p / block);
            let orient = glsl_mod(bi.x + bi.y, 2.0);
            let outer_g = smoothstep(0.0, 0.035, bf.x)
                * smoothstep(1.0, 0.965, bf.x)
                * smoothstep(0.0, 0.035, bf.y)
                * smoothstep(1.0, 0.965, bf.y);
            let split_c = if orient < 0.5 { bf.y } else { bf.x };
            let inner_g = smoothstep(0.0, 0.035, (split_c - 0.5).abs());
            let sub_idx = step(0.5, split_c);
            let tile_var = 0.94 + 0.10 * hash21(bi * 2.0 + Vec2::new(sub_idx, orient));
            Vec3::new(0.75, 0.74, 0.71).lerp(base * tile_var, outer_g * inner_g)
        }
        MaterialStyle::CarpetPlush => {
            let tuft_a = hash21((p * 42.0).floor());
            let tuft_b = hash21((p * 95.0).floor());
            let nap = 0.97 + 0.04 * (p.x * 2.4 + p.y * 1.7).sin();
            base * nap * (0.93 + 0.09 * tuft_a + 0.05 * tuft_b)
        }
        MaterialStyle::CarpetWeave => {
            let row_h = 0.075;
            let dash_w = 0.11;
            let row = (p.y / row_h).floor();
            let xoff = glsl_mod(row, 2.0) * (dash_w * 0.5);
            let cx = fract((p.x + xoff) / dash_w);
            let cy = fract(p.y / row_h);
            let loop_shade = smoothstep(0.0, 0.16, cx)
                * smoothstep(1.0, 0.84, cx)
                * smoothstep(0.0, 0.22, cy)
                * smoothstep(1.0, 0.78, cy);
            let fiber = 0.94 + 0.10 * hash21((p * 55.0).floor());
            base * fiber * (0.84 + 0.20 * loop_shade)
        }
        MaterialStyle::VinylPlank => {
            let plank_w = 0.1778;
            let plank_l = 1.2192;
            let row = (p.y / plank_w).floor();
            let xoff = glsl_mod(row, 4.0) * (plank_l * 0.25);
            let px = fract((p.x + xoff) / plank_l);
            let py = fract(p.y / plank_w);
            let seam = smoothstep(0.0, 0.025, py)
                * smoothstep(1.0, 0.975, py)
                * smoothstep(0.0, 0.010, px)
                * smoothstep(1.0, 0.990, px);
            let tint = 0.94 + 0.10 * hash21(Vec2::new(((p.x + xoff) / plank_l).floor(), row));
            let grain = 0.98 + 0.02 * (p.x * 22.0 + (p.y * 34.0).sin() * 0.8).sin();
            base * tint * grain * (0.76 + 0.24 * seam)
        }
        MaterialStyle::WoodFine => {
            let wp = world_pos * (3.2 / scale);
            let coord = wp.x + wp.z * 0.35;
            let warp = fbm2(Vec2::new(wp.x * 1.4, wp.y * 1.4 + wp.z)) * 3.8;
            let rings = 0.5 + 0.5 * ((coord * 9.0) + warp * 4.5).sin();
            let pores = value_noise(Vec2::new(wp.x * 48.0, wp.y * 14.0 + wp.z * 18.0));
            let dark_wood = base * 0.72;
            let light_wood = base * 1.12;
            rough_mod = (rings - 0.5) * 0.08 + (pores - 0.5) * 0.06;
            dark_wood.lerp(light_wood, rings * 0.7 + pores * 0.3)
        }
        MaterialStyle::FabricWoven => {
            let fp = Vec2::new(
                world_pos.x + world_pos.z * 0.85,
                world_pos.y - world_pos.z * 0.65,
            );
            let fuv = fp * (95.0 / scale);
            let warp = 0.5 + 0.5 * (fuv.x * PI).sin();
            let weft = 0.5 + 0.5 * (fuv.y * PI).sin();
            let slub = 0.93 + 0.14 * value_noise(fp * 28.0);
            let weave = 0.86 + 0.20 * (0.5 * (warp + weft));
            rough_mod = 0.05;
            base * weave * slub
        }
        MaterialStyle::Leather => {
            let lp =
                Vec2::new(world_pos.x + world_pos.z, world_pos.y + world_pos.z) * (26.0 / scale);
            let pebble = value_noise(lp * 2.8) * 0.65 + value_noise(lp * 6.5) * 0.35;
            let patina = 0.92 + 0.14 * fbm2(lp * 0.35);
            rough_mod = (pebble - 0.5) * 0.16;
            base * patina * (0.90 + 0.17 * pebble)
        }
        MaterialStyle::Marble => {
            let mp = Vec2::new(
                world_pos.x + world_pos.z * 0.7,
                world_pos.y - world_pos.z * 0.5,
            ) * (1.6 / scale);
            let w1 = fbm2(mp);
            let w2 = fbm2(mp * 2.2 + Vec2::new(w1 * 1.9, -w1 * 1.4));
            let vein = (1.0
                - (mp.x * 2.4 + mp.y * 1.3 + w2 * 3.6)
                    .mul_add(2.0, 0.0)
                    .sin()
                    .abs())
            .powi(6);
            let vein_col = (base * 0.54).lerp(Vec3::new(0.42, 0.44, 0.48), 0.35);
            rough_mod = vein * 0.08;
            base.lerp(vein_col, vein * 0.68)
        }
        MaterialStyle::Granite => {
            let gp = Vec2::new(
                world_pos.x + world_pos.z * 0.9,
                world_pos.y + world_pos.z * 0.9,
            ) * (22.0 / scale);
            let f1 = value_noise(gp * 2.4);
            let f2 = hash21((gp * 6.0).floor());
            let fleck_dark = step(0.84, f2);
            let fleck_light = step(0.90, hash21((gp * 5.0 + Vec2::new(9.2, 4.1)).floor()));
            let mut col = base * (0.91 + 0.16 * f1);
            col = col.lerp(base * 0.45, fleck_dark * 0.55);
            col.lerp((base * 1.28).min(Vec3::ONE), fleck_light * 0.45)
        }
        MaterialStyle::BrushedMetal => {
            let bp = Vec2::new(
                world_pos.x + world_pos.z * 0.6,
                world_pos.y + world_pos.z * 0.6,
            ) * (40.0 / scale);
            let brush = value_noise(Vec2::new(bp.x * 0.35, bp.y * 14.0));
            rough_mod = (brush - 0.5) * 0.08;
            base * (0.94 + 0.10 * brush)
        }
        MaterialStyle::Porcelain => {
            let glaze = 0.985
                + 0.025
                    * fbm2(Vec2::new(world_pos.x + world_pos.z, world_pos.y + world_pos.z) * 2.0);
            base * glaze
        }
        MaterialStyle::Foliage => {
            let fp2 = Vec2::new(world_pos.x + world_pos.z, world_pos.y + world_pos.z) * 9.0;
            let leaf_var = 0.84 + 0.30 * fbm2(fp2);
            base * leaf_var
        }
        MaterialStyle::Grass => {
            let macro_n = fbm2(p * 0.45);
            let clump = fbm2(p * 2.8 + Vec2::new(5.3, 1.7));
            let blades = hash21((p * 36.0).floor());
            let warm_tint = Vec3::new(0.92, 0.96, 0.86).lerp(Vec3::new(1.06, 1.03, 0.88), macro_n);
            rough_mod = (1.0 - blades) * 0.06;
            base * warm_tint * (0.84 + 0.24 * clump) * (0.90 + 0.16 * blades)
        }
        MaterialStyle::Solid | MaterialStyle::Glass => {
            base * (0.985 + 0.025 * hash21((p * 12.0).floor()))
        }
    };

    (col.max(Vec3::ZERO), rough_mod)
}

/// Evaluate low-frequency RGB anti-tiling macro modulation for infinite ground-plane grass
/// at world coordinates `world_xy` (**meters**).
pub fn evaluate_ground_macro_modulation(world_xy: Vec2) -> Vec3 {
    let m1 = fbm2(world_xy * 0.11 + Vec2::new(3.1, 7.4));
    let m2 = fbm2(world_xy * 0.37 - Vec2::new(9.2, 2.8));
    let warm_cool = Vec3::new(0.93, 0.97, 0.88).lerp(Vec3::new(1.07, 1.03, 0.89), m1);
    warm_cool * (0.86 + 0.26 * m2)
}

#[cfg(test)]
mod tests {
    use super::*;

    const ALL_STYLES: [MaterialStyle; 27] = [
        MaterialStyle::Solid,
        MaterialStyle::Wood,
        MaterialStyle::Tile,
        MaterialStyle::Brick,
        MaterialStyle::Siding,
        MaterialStyle::Stone,
        MaterialStyle::Shingle,
        MaterialStyle::Glass,
        MaterialStyle::Concrete,
        MaterialStyle::Herringbone,
        MaterialStyle::Chevron,
        MaterialStyle::TileOffsetHalf,
        MaterialStyle::TileOffsetThird,
        MaterialStyle::TileHex,
        MaterialStyle::TileBasketweave,
        MaterialStyle::CarpetPlush,
        MaterialStyle::CarpetWeave,
        MaterialStyle::VinylPlank,
        MaterialStyle::WoodFine,
        MaterialStyle::FabricWoven,
        MaterialStyle::Leather,
        MaterialStyle::Marble,
        MaterialStyle::Granite,
        MaterialStyle::BrushedMetal,
        MaterialStyle::Porcelain,
        MaterialStyle::Foliage,
        MaterialStyle::Grass,
    ];

    #[test]
    fn all_26_styles_produce_finite_non_negative_srgb_including_negative_coords() {
        let base = Vec3::new(0.6, 0.45, 0.35);
        for style in ALL_STYLES {
            for pt in [
                ([0.1, 0.2], Vec3::new(0.1, 0.2, 1.3)),
                ([-2.4, -1.7], Vec3::new(-2.4, -1.7, 0.8)),
            ] {
                let (c, rmod) =
                    evaluate_procedural_srgb(base, style, pt.0, pt.1, Vec3::Z, 1.0, 15.0);
                assert!(c.is_finite() && c.min_element() >= 0.0);
                assert!(rmod.is_finite());
            }
        }
    }

    #[test]
    fn patterned_styles_exhibit_spatial_variation_and_roughness_modulation() {
        let base = Vec3::new(0.58, 0.50, 0.42);
        let patterned = [
            MaterialStyle::Shingle,
            MaterialStyle::Siding,
            MaterialStyle::Brick,
            MaterialStyle::Wood,
            MaterialStyle::Tile,
            MaterialStyle::Marble,
            MaterialStyle::Granite,
            MaterialStyle::Concrete,
            MaterialStyle::Herringbone,
            MaterialStyle::Chevron,
            MaterialStyle::TileHex,
        ];
        for style in patterned {
            let mut min_c = Vec3::splat(f32::INFINITY);
            let mut max_c = Vec3::splat(f32::NEG_INFINITY);
            for i in 0..24 {
                let t = i as f32 * 0.043;
                let (c, _) = evaluate_procedural_srgb(
                    base,
                    style,
                    [t * 1.7 - 0.5, t * 2.3 - 0.7],
                    Vec3::new(t * 1.7 - 0.5, t * 2.3 - 0.7, t * 0.9 + 0.1),
                    Vec3::Z,
                    1.0,
                    0.0,
                );
                min_c = min_c.min(c);
                max_c = max_c.max(c);
            }
            assert!(
                (max_c - min_c).max_element() > 0.02,
                "style {style:?} had no spatial variation"
            );
        }

        let (_, tile_grout_rmod) = evaluate_procedural_srgb(
            base,
            MaterialStyle::Tile,
            [0.001, 0.001],
            Vec3::ZERO,
            Vec3::Z,
            1.0,
            0.0,
        );
        assert!(tile_grout_rmod > 0.1);
    }
}
