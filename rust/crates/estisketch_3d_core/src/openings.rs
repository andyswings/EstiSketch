//! Parametric multi-part 3D generators for EstiSketch doors, garage doors, and windows.

use glam::{Vec2, Vec3};

use crate::materials::{
    barn_door_leaf_material, door_leaf_material, glass_material, hardware_material,
    trim_material_with_color,
};
use crate::mesh::{LightPortal, MeshBuilder, MeshPart, PartFlags};
use crate::scene_ir::{OpeningIR, WallIR, WallSegmentIR};

struct OpeningDims {
    origin: Vec3,
    rot_z: f32,
    w: f32,
    h: f32,
    depth: f32,
}

struct OpeningBuilders<'a> {
    frame: &'a mut MeshBuilder,
    leaf: &'a mut MeshBuilder,
    glass: &'a mut MeshBuilder,
    hw: &'a mut MeshBuilder,
}

fn compute_opening_dims(
    opening: &OpeningIR,
    seg: &WallSegmentIR,
    z_base: f32,
) -> Option<OpeningDims> {
    let p0 = Vec2::new(seg.start_m[0] as f32, seg.start_m[1] as f32);
    let p1 = Vec2::new(seg.end_m[0] as f32, seg.end_m[1] as f32);
    let delta = p1 - p0;
    let seg_len = delta.length();
    if seg_len <= 1e-4 {
        return None;
    }
    let d = delta / seg_len;
    let rot_z = d.y.atan2(d.x);

    let w = (opening.width_m as f32).max(0.18);
    let h = (opening.height_m as f32).max(0.24);
    let depth = (opening.depth_m as f32).max(0.06);
    let x_start = opening.x_local_m as f32;
    let z0 = z_base + opening.z_local_m as f32;
    let origin_xy = p0 + d * (x_start + w * 0.5);
    Some(OpeningDims {
        origin: Vec3::new(origin_xy.x, origin_xy.y, z0),
        rot_z,
        w,
        h,
        depth,
    })
}

/// Extract an exterior [`LightPortal`] quad for windows and open/glazed exterior doors.
///
/// Returns `None` for interior openings or solid opaque doors. Dimensions and coordinates are
/// returned in centered **meters** (Z-up).
pub fn extract_opening_portal(
    opening: &OpeningIR,
    wall: &WallIR,
    seg: &WallSegmentIR,
    z_base: f32,
) -> Option<LightPortal> {
    if !seg.exterior {
        return None;
    }
    if opening.kind == "door" {
        let style = opening.style.to_lowercase();
        let is_open_or_glazed = [
            "frame",
            "open",
            "arch",
            "sliding",
            "french",
            "glass",
            "patio",
            "storefront",
            "sidelight",
        ]
        .iter()
        .any(|tok| style.contains(tok));
        if !is_open_or_glazed {
            return None;
        }
    }
    let dims = compute_opening_dims(opening, seg, z_base)?;
    let jamb = 0.05f32;
    let width_m = (dims.w - 2.0 * jamb).max(0.10);
    let height_m = (dims.h - 2.0 * jamb).max(0.12);
    let (sr, cr) = dims.rot_z.sin_cos();
    Some(LightPortal {
        opening_id: opening.id.clone(),
        level_id: wall.level_id.clone(),
        center_m: [dims.origin.x, dims.origin.y, dims.origin.z + dims.h * 0.5],
        tangent_u: [cr, sr, 0.0],
        tangent_v: [0.0, 0.0, 1.0],
        normal: [-sr, cr, 0.0],
        width_m,
        height_m,
        area_m2: width_m * height_m,
    })
}

/// Emit frame, casing, sill nose, door leaf / window sashes, hardware, and glazing.
pub fn emit_opening_meshes(
    opening: &OpeningIR,
    wall: &WallIR,
    seg: &WallSegmentIR,
    z_base: f32,
    parts: &mut Vec<MeshPart>,
) {
    let Some(dims) = compute_opening_dims(opening, seg, z_base) else {
        return;
    };

    let mut frame_mb = MeshBuilder::new();
    let mut leaf_mb = MeshBuilder::new();
    let mut glass_mb = MeshBuilder::new();
    let mut hw_mb = MeshBuilder::new();
    let mut mb = OpeningBuilders {
        frame: &mut frame_mb,
        leaf: &mut leaf_mb,
        glass: &mut glass_mb,
        hw: &mut hw_mb,
    };

    if opening.kind == "door" {
        build_door(opening, &dims, &mut mb);
    } else {
        build_window(opening, &dims, &mut mb);
    }

    let flags = PartFlags::default();
    if let Some(p) = frame_mb.into_part(
        &opening.id,
        "opening",
        &wall.level_id,
        "Frame",
        flags,
        trim_material_with_color(opening.casing_color),
    ) {
        parts.push(p);
    }
    let leaf_mat = if opening.kind == "door" && opening.style.to_lowercase().contains("barn") {
        barn_door_leaf_material(&opening.panel_material)
    } else {
        door_leaf_material(&opening.style)
    };
    if let Some(p) = leaf_mb.into_part(
        &opening.id,
        "opening",
        &wall.level_id,
        "Leaf",
        flags,
        leaf_mat,
    ) {
        parts.push(p);
    }
    if let Some(p) = hw_mb.into_part(
        &opening.id,
        "opening",
        &wall.level_id,
        "Hardware",
        flags,
        hardware_material(),
    ) {
        parts.push(p);
    }
    if let Some(p) = glass_mb.into_part(
        &opening.id,
        "opening",
        &wall.level_id,
        "Glass",
        flags,
        glass_material(),
    ) {
        parts.push(p);
    }
}

fn emit_face_casing(frame_mb: &mut MeshBuilder, dims: &OpeningDims, profile: &str, bottom_z: f32) {
    let OpeningDims {
        origin,
        rot_z,
        w,
        h,
        depth,
    } = *dims;
    let norm = profile.trim().to_lowercase();
    if norm == "none" {
        return;
    }
    let (casing_w, casing_t) = match norm.as_str() {
        "modern" => (0.044f32, 0.012f32),
        "craftsman" => (0.089f32, 0.019f32),
        "colonial" => (0.082f32, 0.018f32),
        _ => (0.064f32, 0.016f32),
    };
    let head_overlap = if bottom_z > 0.01 { 0.25 } else { 0.15 };
    let head_bot = (h - casing_w * head_overlap).max(bottom_z + 0.02);
    let leg_h = (head_bot - bottom_z).max(0.02);
    let leg_z = 0.5 * (bottom_z + head_bot);

    for sign in [-1.0f32, 1.0f32] {
        let side_y = sign * (depth * 0.5 + casing_t * 0.5);
        frame_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(-w * 0.5 - casing_w * 0.2, side_y, leg_z),
            Vec3::new(casing_w, casing_t, leg_h),
        );
        frame_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(w * 0.5 + casing_w * 0.2, side_y, leg_z),
            Vec3::new(casing_w, casing_t, leg_h),
        );
        let head_center_z = if bottom_z > 0.01 {
            h + casing_w * 0.25
        } else {
            h + casing_w * 0.35
        };
        let head_w = w + casing_w * 1.4;
        frame_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, side_y, head_center_z),
            Vec3::new(head_w, casing_t, casing_w),
        );
        if norm == "craftsman" {
            // Overhanging lintel crown cap above craftsman head casing.
            let cap_h = 0.026f32;
            let cap_t = casing_t + 0.014f32;
            let cap_y = sign * (depth * 0.5 + cap_t * 0.5);
            let cap_z = head_center_z + casing_w * 0.5 + cap_h * 0.5;
            frame_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, cap_y, cap_z),
                Vec3::new(head_w + 0.06, cap_t, cap_h),
            );
        } else if norm == "colonial" {
            // Outer protruding backband framing the head casing.
            let band_h = 0.020f32;
            let band_t = casing_t + 0.009f32;
            let band_y = sign * (depth * 0.5 + band_t * 0.5);
            let band_z = head_center_z + casing_w * 0.5 + band_h * 0.5;
            frame_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, band_y, band_z),
                Vec3::new(head_w + 0.036, band_t, band_h),
            );
        }
    }
}

fn emit_door_casing_and_jambs_with_profile(
    frame_mb: &mut MeshBuilder,
    dims: &OpeningDims,
    jamb_w: f32,
    casing_profile: &str,
) {
    let OpeningDims {
        origin,
        rot_z,
        w,
        h,
        depth,
    } = *dims;
    let frame_d = depth;
    frame_mb.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(-w * 0.5 + jamb_w * 0.5, 0.0, h * 0.5),
        Vec3::new(jamb_w, frame_d, h),
    );
    frame_mb.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(w * 0.5 - jamb_w * 0.5, 0.0, h * 0.5),
        Vec3::new(jamb_w, frame_d, h),
    );
    frame_mb.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(0.0, 0.0, h - jamb_w * 0.5),
        Vec3::new((w - 2.0 * jamb_w).max(0.02), frame_d, jamb_w),
    );
    emit_face_casing(frame_mb, dims, casing_profile, 0.0);
}

struct LeafPlacement {
    origin: Vec3,
    rot_z: f32,
    center_x: f32,
    center_y: f32,
    leaf_w: f32,
    leaf_h: f32,
    handle_on_right: bool,
    with_handle: bool,
}

fn push_shaker_door_leaf(leaf_mb: &mut MeshBuilder, hw_mb: &mut MeshBuilder, lp: &LeafPlacement) {
    let t = 0.044f32;
    let stile = (lp.leaf_w * 0.14).clamp(0.06, 0.11);
    let rail = 0.11f32;
    let mid_h = (lp.leaf_h - 2.0 * rail).max(0.1);
    let panel_inner_w = (lp.leaf_w - 2.0 * stile).max(0.04);

    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(
            lp.center_x - lp.leaf_w * 0.5 + stile * 0.5,
            lp.center_y,
            lp.leaf_h * 0.5,
        ),
        Vec3::new(stile, t, lp.leaf_h),
    );
    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(
            lp.center_x + lp.leaf_w * 0.5 - stile * 0.5,
            lp.center_y,
            lp.leaf_h * 0.5,
        ),
        Vec3::new(stile, t, lp.leaf_h),
    );
    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(lp.center_x, lp.center_y, rail * 0.5),
        Vec3::new(panel_inner_w, t, rail),
    );
    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(lp.center_x, lp.center_y, lp.leaf_h * 0.42),
        Vec3::new(panel_inner_w, t, 0.08),
    );
    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(lp.center_x, lp.center_y, lp.leaf_h - rail * 0.5),
        Vec3::new(panel_inner_w, t, rail),
    );
    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(lp.center_x, lp.center_y, rail + mid_h * 0.5),
        Vec3::new((panel_inner_w + 0.01).max(0.04), 0.022, mid_h),
    );

    if lp.with_handle {
        let hx = if lp.handle_on_right {
            lp.center_x + lp.leaf_w * 0.5 - stile * 0.6
        } else {
            lp.center_x - lp.leaf_w * 0.5 + stile * 0.6
        };
        let dir_x = if lp.handle_on_right { -0.055 } else { 0.055 };
        for sy in [-(t * 0.5 + 0.025), t * 0.5 + 0.025] {
            hw_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(hx, lp.center_y + sy * 0.5, 0.92),
                Vec3::new(0.028, 0.05, 0.052),
            );
            hw_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(hx + dir_x * 0.5, lp.center_y + sy, 0.92),
                Vec3::new(0.11, 0.018, 0.022),
            );
        }
    }
}

struct ZBraceSpec {
    origin: Vec3,
    rot_z: f32,
    p_a: Vec2,
    p_b: Vec2,
    width: f32,
    y0: f32,
    y1: f32,
}

fn push_local_z_brace(mb: &mut MeshBuilder, spec: &ZBraceSpec) {
    let delta = spec.p_b - spec.p_a;
    let len = delta.length();
    if len <= 1e-4 {
        return;
    }
    let u = delta / len;
    let v = Vec2::new(-u.y, u.x) * (spec.width * 0.5);
    let (sr, cr) = spec.rot_z.sin_cos();
    let to_world = |lx: f32, ly: f32, lz: f32| -> Vec3 {
        spec.origin + Vec3::new(lx * cr - ly * sr, lx * sr + ly * cr, lz)
    };
    let c0 = spec.p_a - v;
    let c1 = spec.p_b - v;
    let c2 = spec.p_b + v;
    let c3 = spec.p_a + v;
    let a0 = to_world(c0.x, spec.y0, c0.y);
    let a1 = to_world(c1.x, spec.y0, c1.y);
    let a2 = to_world(c2.x, spec.y0, c2.y);
    let a3 = to_world(c3.x, spec.y0, c3.y);
    let b0 = to_world(c0.x, spec.y1, c0.y);
    let b1 = to_world(c1.x, spec.y1, c1.y);
    let b2 = to_world(c2.x, spec.y1, c2.y);
    let b3 = to_world(c3.x, spec.y1, c3.y);
    // Ensure consistent outward winding regardless of sign of y1 - y0.
    if spec.y1 >= spec.y0 {
        mb.push_quad(b0, b1, b2, b3);
        mb.push_quad(a3, a2, a1, a0);
        mb.push_quad(a0, a1, b1, b0);
        mb.push_quad(a1, a2, b2, b1);
        mb.push_quad(a2, a3, b3, b2);
        mb.push_quad(a3, a0, b0, b3);
    } else {
        mb.push_quad(a0, a1, a2, a3);
        mb.push_quad(b3, b2, b1, b0);
        mb.push_quad(b0, b1, a1, a0);
        mb.push_quad(b1, b2, a2, a1);
        mb.push_quad(b2, b3, a3, a2);
        mb.push_quad(b3, b0, a0, a3);
    }
}

fn push_barn_swing_door_leaf(
    leaf_mb: &mut MeshBuilder,
    hw_mb: &mut MeshBuilder,
    lp: &LeafPlacement,
    is_t111: bool,
) {
    let slab_t = 0.036f32;
    let trim_w = 0.089f32; // actual 1x4 width (~3.5")
    let trim_t = 0.019f32; // actual 1x4 thickness (~3/4")
    let half_w = lp.leaf_w * 0.5;
    let left_x = lp.center_x - half_w;
    let right_x = lp.center_x + half_w;

    // Main plywood or T-111 slab
    leaf_mb.push_oriented_box(
        lp.origin,
        lp.rot_z,
        Vec3::new(lp.center_x, lp.center_y, lp.leaf_h * 0.5),
        Vec3::new(lp.leaf_w, slab_t, lp.leaf_h),
    );

    // Subtle vertical groove accent battens at 8" OC for T-111 panels
    if is_t111 {
        let groove_pitch = 0.2032f32;
        let inner_lo = left_x + trim_w + 0.04;
        let inner_hi = right_x - trim_w - 0.04;
        let groove_h = (lp.leaf_h - 2.0 * trim_w).max(0.08);
        let mut gx = inner_lo + 0.08;
        while gx < inner_hi {
            leaf_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(gx, lp.center_y, lp.leaf_h * 0.5),
                Vec3::new(0.010, slab_t + 0.006, groove_h),
            );
            gx += groove_pitch;
        }
    }

    let inner_w = (lp.leaf_w - 2.0 * trim_w).max(0.04);
    let hinge_is_left = lp.handle_on_right;
    let hinge_x = if hinge_is_left { left_x } else { right_x };
    let latch_x = if hinge_is_left { right_x } else { left_x };
    let brace_x_a = if hinge_is_left {
        left_x + trim_w * 0.7
    } else {
        right_x - trim_w * 0.7
    };
    let brace_x_b = if hinge_is_left {
        right_x - trim_w * 0.7
    } else {
        left_x + trim_w * 0.7
    };
    let brace_z_a = trim_w * 0.8;
    let brace_z_b = (lp.leaf_h - trim_w * 0.8).max(brace_z_a + 0.05);

    let hinge_count = if lp.leaf_h >= 1.8 { 3usize } else { 2usize };
    let strap_len = (lp.leaf_w * 0.30).clamp(0.14, 0.26);
    let hinge_dir = if hinge_is_left { 1.0f32 } else { -1.0f32 };
    let latch_dir = -hinge_dir;

    for y_sign in [-1.0f32, 1.0f32] {
        let trim_y = lp.center_y + y_sign * (slab_t * 0.5 + trim_t * 0.5);
        // Perimeter 1x4 stiles and rails
        leaf_mb.push_oriented_box(
            lp.origin,
            lp.rot_z,
            Vec3::new(left_x + trim_w * 0.5, trim_y, lp.leaf_h * 0.5),
            Vec3::new(trim_w, trim_t, lp.leaf_h),
        );
        leaf_mb.push_oriented_box(
            lp.origin,
            lp.rot_z,
            Vec3::new(right_x - trim_w * 0.5, trim_y, lp.leaf_h * 0.5),
            Vec3::new(trim_w, trim_t, lp.leaf_h),
        );
        leaf_mb.push_oriented_box(
            lp.origin,
            lp.rot_z,
            Vec3::new(lp.center_x, trim_y, trim_w * 0.5),
            Vec3::new(inner_w, trim_t, trim_w),
        );
        leaf_mb.push_oriented_box(
            lp.origin,
            lp.rot_z,
            Vec3::new(lp.center_x, trim_y, lp.leaf_h - trim_w * 0.5),
            Vec3::new(inner_w, trim_t, trim_w),
        );
        // Diagonal Z-brace board rising from bottom-hinge corner to top-latch corner
        let y0 = lp.center_y + y_sign * (slab_t * 0.5);
        let y1 = lp.center_y + y_sign * (slab_t * 0.5 + trim_t);
        push_local_z_brace(
            leaf_mb,
            &ZBraceSpec {
                origin: lp.origin,
                rot_z: lp.rot_z,
                p_a: Vec2::new(brace_x_a, brace_z_a),
                p_b: Vec2::new(brace_x_b, brace_z_b),
                width: trim_w * 0.85,
                y0,
                y1,
            },
        );

        // Black T-strap hinges on the hinge edge
        let hw_y = lp.center_y + y_sign * (slab_t * 0.5 + trim_t + 0.008);
        for hi in 0..hinge_count {
            let frac = match (hinge_count, hi) {
                (2, 0) => 0.16,
                (2, _) => 0.84,
                (_, 0) => 0.14,
                (_, 1) => 0.50,
                _ => 0.86,
            };
            let hz = lp.leaf_h * frac;
            // Hinge barrel + vertical T-plate
            hw_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(hinge_x + hinge_dir * 0.020, hw_y, hz),
                Vec3::new(0.040, 0.012, 0.13),
            );
            // Horizontal tapered strap arm
            hw_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(hinge_x + hinge_dir * (strap_len * 0.5), hw_y, hz),
                Vec3::new(strap_len, 0.010, 0.036),
            );
        }

        // T-handle / latch bar on the latch side
        if lp.with_handle {
            let handle_x = latch_x + latch_dir * (trim_w * 0.55);
            hw_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(handle_x, hw_y + y_sign * 0.012, 0.96),
                Vec3::new(0.032, 0.024, 0.10),
            );
            hw_mb.push_oriented_box(
                lp.origin,
                lp.rot_z,
                Vec3::new(handle_x, hw_y + y_sign * 0.028, 0.96),
                Vec3::new(0.11, 0.014, 0.020),
            );
        }
    }
}

fn build_door(opening: &OpeningIR, dims: &OpeningDims, mb: &mut OpeningBuilders<'_>) {
    let jamb_w = 0.042f32;
    emit_door_casing_and_jambs_with_profile(mb.frame, dims, jamb_w, &opening.casing_profile);

    let OpeningDims {
        origin,
        rot_z,
        w,
        h,
        depth,
    } = *dims;
    let inner_w = (w - 2.0 * jamb_w).max(0.10);
    let inner_h = (h - jamb_w).max(0.12);
    let style = opening.style.to_lowercase();

    if style.contains("frame") || style.contains("open") || style.contains("arch") {
        return;
    }

    if style.contains("garage") {
        mb.frame.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, 0.015),
            Vec3::new(w, depth, 0.03),
        );
        let rows = 4usize;
        let row_h = inner_h / (rows as f32);
        let cols = ((inner_w / 0.85).round() as usize).clamp(2, 6);
        let col_w = inner_w / (cols as f32);

        for r in 0..rows {
            let cz = (r as f32 + 0.5) * row_h;
            if r == rows - 1 {
                mb.leaf.push_oriented_box(
                    origin,
                    rot_z,
                    Vec3::new(0.0, 0.0, cz - row_h * 0.36),
                    Vec3::new(inner_w, 0.048, row_h * 0.28),
                );
                mb.leaf.push_oriented_box(
                    origin,
                    rot_z,
                    Vec3::new(0.0, 0.0, cz + row_h * 0.36),
                    Vec3::new(inner_w, 0.048, row_h * 0.28),
                );
                for c in 0..=cols {
                    let mx = -inner_w * 0.5 + (c as f32) * col_w;
                    mb.leaf.push_oriented_box(
                        origin,
                        rot_z,
                        Vec3::new(mx, 0.0, cz),
                        Vec3::new(0.055, 0.048, row_h - 0.01),
                    );
                }
                mb.glass.push_oriented_box(
                    origin,
                    rot_z,
                    Vec3::new(0.0, 0.0, cz),
                    Vec3::new((inner_w - 0.08).max(0.1), 0.016, (row_h * 0.44).max(0.08)),
                );
            } else {
                mb.leaf.push_oriented_box(
                    origin,
                    rot_z,
                    Vec3::new(0.0, 0.0, cz),
                    Vec3::new(inner_w, 0.038, row_h - 0.012),
                );
                for c in 0..=cols {
                    let sx = -inner_w * 0.5 + (c as f32) * col_w;
                    mb.leaf.push_oriented_box(
                        origin,
                        rot_z,
                        Vec3::new(sx, 0.0, cz),
                        Vec3::new(0.055, 0.050, row_h - 0.012),
                    );
                }
            }
        }
        return;
    }

    mb.frame.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(0.0, 0.0, 0.010),
        Vec3::new(inner_w, depth + 0.02, 0.020),
    );

    if style.contains("barn") {
        let is_t111 = !opening.panel_material.trim().to_lowercase().contains("ply");
        if style.contains("double") {
            let half_w = inner_w * 0.5 - 0.004;
            push_barn_swing_door_leaf(
                mb.leaf,
                mb.hw,
                &LeafPlacement {
                    origin,
                    rot_z,
                    center_x: -inner_w * 0.25,
                    center_y: 0.0,
                    leaf_w: half_w,
                    leaf_h: inner_h,
                    handle_on_right: true,
                    with_handle: true,
                },
                is_t111,
            );
            push_barn_swing_door_leaf(
                mb.leaf,
                mb.hw,
                &LeafPlacement {
                    origin,
                    rot_z,
                    center_x: inner_w * 0.25,
                    center_y: 0.0,
                    leaf_w: half_w,
                    leaf_h: inner_h,
                    handle_on_right: false,
                    with_handle: true,
                },
                is_t111,
            );
        } else {
            let handle_on_right = !opening.swing.eq_ignore_ascii_case("right");
            push_barn_swing_door_leaf(
                mb.leaf,
                mb.hw,
                &LeafPlacement {
                    origin,
                    rot_z,
                    center_x: 0.0,
                    center_y: 0.0,
                    leaf_w: inner_w,
                    leaf_h: inner_h,
                    handle_on_right,
                    with_handle: true,
                },
                is_t111,
            );
        }
    } else if style.contains("double") {
        let half_w = inner_w * 0.5 - 0.004;
        push_shaker_door_leaf(
            mb.leaf,
            mb.hw,
            &LeafPlacement {
                origin,
                rot_z,
                center_x: -inner_w * 0.25,
                center_y: 0.0,
                leaf_w: half_w,
                leaf_h: inner_h,
                handle_on_right: true,
                with_handle: true,
            },
        );
        push_shaker_door_leaf(
            mb.leaf,
            mb.hw,
            &LeafPlacement {
                origin,
                rot_z,
                center_x: inner_w * 0.25,
                center_y: 0.0,
                leaf_w: half_w,
                leaf_h: inner_h,
                handle_on_right: false,
                with_handle: true,
            },
        );
    } else if style.contains("sliding") {
        let panel_w = inner_w * 0.53;
        for (idx, (px, py)) in [(-inner_w * 0.23, -0.026), (inner_w * 0.23, 0.026)]
            .into_iter()
            .enumerate()
        {
            let sw = 0.065f32;
            mb.leaf.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(px - panel_w * 0.5 + sw * 0.5, py, inner_h * 0.5),
                Vec3::new(sw, 0.04, inner_h),
            );
            mb.leaf.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(px + panel_w * 0.5 - sw * 0.5, py, inner_h * 0.5),
                Vec3::new(sw, 0.04, inner_h),
            );
            mb.leaf.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(px, py, 0.06),
                Vec3::new(panel_w, 0.04, 0.12),
            );
            mb.leaf.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(px, py, inner_h - 0.06),
                Vec3::new(panel_w, 0.04, 0.12),
            );
            mb.glass.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(px, py, inner_h * 0.5),
                Vec3::new(
                    (panel_w - 2.0 * sw).max(0.08),
                    0.014,
                    (inner_h - 0.24).max(0.1),
                ),
            );
            let pull_x = if idx == 0 {
                px + panel_w * 0.5 - sw * 0.5
            } else {
                px - panel_w * 0.5 + sw * 0.5
            };
            mb.hw.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(pull_x, py - 0.035, 1.0),
                Vec3::new(0.022, 0.025, 0.22),
            );
        }
    } else if style.contains("pocket") {
        let panel_w = inner_w * 0.72;
        push_shaker_door_leaf(
            mb.leaf,
            mb.hw,
            &LeafPlacement {
                origin,
                rot_z,
                center_x: inner_w * 0.5 - panel_w * 0.5,
                center_y: 0.0,
                leaf_w: panel_w,
                leaf_h: inner_h,
                handle_on_right: false,
                with_handle: false,
            },
        );
        mb.hw.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(inner_w * 0.5 - panel_w + 0.045, 0.0, 0.94),
            Vec3::new(0.026, 0.05, 0.12),
        );
    } else if style.contains("bi-fold") || style.contains("bifold") {
        let panel_w = inner_w * 0.38;
        push_shaker_door_leaf(
            mb.leaf,
            mb.hw,
            &LeafPlacement {
                origin,
                rot_z: rot_z + 0.45,
                center_x: -inner_w * 0.28,
                center_y: -0.06,
                leaf_w: panel_w,
                leaf_h: inner_h,
                handle_on_right: true,
                with_handle: true,
            },
        );
        push_shaker_door_leaf(
            mb.leaf,
            mb.hw,
            &LeafPlacement {
                origin,
                rot_z: rot_z - 0.45,
                center_x: inner_w * 0.28,
                center_y: -0.06,
                leaf_w: panel_w,
                leaf_h: inner_h,
                handle_on_right: false,
                with_handle: true,
            },
        );
    } else if style.contains("lite") || style.contains("glass") {
        let is_full = style.contains("full");
        let bot_h = if is_full { 0.18 } else { inner_h * 0.42 };
        let glass_h = (inner_h - bot_h - 0.09).max(0.18);
        let glass_z = bot_h + glass_h * 0.5;
        let stile = 0.085f32;
        mb.leaf.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, bot_h * 0.5),
            Vec3::new(inner_w, 0.044, bot_h),
        );
        mb.leaf.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(-inner_w * 0.5 + stile * 0.5, 0.0, glass_z),
            Vec3::new(stile, 0.044, glass_h),
        );
        mb.leaf.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(inner_w * 0.5 - stile * 0.5, 0.0, glass_z),
            Vec3::new(stile, 0.044, glass_h),
        );
        mb.leaf.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, inner_h - 0.045),
            Vec3::new(inner_w, 0.044, 0.09),
        );
        mb.leaf.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, glass_z),
            Vec3::new(0.022, 0.032, glass_h),
        );
        mb.leaf.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, glass_z),
            Vec3::new((inner_w - 2.0 * stile).max(0.05), 0.032, 0.022),
        );
        mb.glass.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, glass_z),
            Vec3::new((inner_w - 2.0 * stile).max(0.05), 0.014, glass_h),
        );
        let handle_right = opening.swing != "right";
        let hx = if handle_right {
            inner_w * 0.5 - stile * 0.5
        } else {
            -inner_w * 0.5 + stile * 0.5
        };
        mb.hw.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(hx, 0.0, 0.92),
            Vec3::new(0.04, 0.11, 0.032),
        );
    } else {
        push_shaker_door_leaf(
            mb.leaf,
            mb.hw,
            &LeafPlacement {
                origin,
                rot_z,
                center_x: 0.0,
                center_y: 0.0,
                leaf_w: inner_w,
                leaf_h: inner_h,
                handle_on_right: opening.swing != "right",
                with_handle: true,
            },
        );
    }
}

fn build_window(opening: &OpeningIR, dims: &OpeningDims, mb: &mut OpeningBuilders<'_>) {
    let OpeningDims {
        origin,
        rot_z,
        w,
        h,
        depth,
    } = *dims;
    let jamb_w = 0.042f32;
    let frame_d = depth;
    let sill_d = depth + 0.072;
    let sill_top = jamb_w * 1.075;
    let head_jamb_bot = h - jamb_w;
    let side_jamb_h = (head_jamb_bot - sill_top).max(0.02);
    let side_jamb_z = 0.5 * (sill_top + head_jamb_bot);
    mb.frame.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(-w * 0.5 + jamb_w * 0.5, 0.0, side_jamb_z),
        Vec3::new(jamb_w, frame_d, side_jamb_h),
    );
    mb.frame.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(w * 0.5 - jamb_w * 0.5, 0.0, side_jamb_z),
        Vec3::new(jamb_w, frame_d, side_jamb_h),
    );
    mb.frame.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(0.0, 0.0, h - jamb_w * 0.5),
        Vec3::new(w, frame_d, jamb_w),
    );
    mb.frame.push_oriented_box(
        origin,
        rot_z,
        Vec3::new(0.0, 0.0, jamb_w * 0.5),
        Vec3::new(w + 0.08, sill_d, jamb_w * 1.15),
    );

    emit_face_casing(mb.frame, dims, &opening.casing_profile, sill_top);

    let inner_w = (w - 2.0 * jamb_w).max(0.08);
    let inner_h = (h - 2.0 * jamb_w).max(0.08);
    let style = opening.style.to_lowercase();

    if style.contains("sliding") {
        let sw = inner_w * 0.52;
        for (px, py) in [(-inner_w * 0.24, -0.018), (inner_w * 0.24, 0.018)] {
            emit_sash_perimeter(mb.frame, dims, Vec3::new(px, py, h * 0.5), sw, inner_h);
            mb.glass.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(px, py, h * 0.5),
                Vec3::new((sw - 0.06).max(0.05), 0.012, (inner_h - 0.06).max(0.05)),
            );
        }
        mb.hw.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, -0.01, h * 0.5),
            Vec3::new(0.025, 0.04, 0.04),
        );
    } else if style.contains("double") {
        let sh = inner_h * 0.52;
        for (pz, py) in [(jamb_w + sh * 0.5, -0.018), (h - jamb_w - sh * 0.5, 0.018)] {
            emit_sash_perimeter(mb.frame, dims, Vec3::new(0.0, py, pz), inner_w, sh);
            mb.glass.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, py, pz),
                Vec3::new((inner_w - 0.06).max(0.05), 0.012, (sh - 0.06).max(0.05)),
            );
        }
        mb.hw.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, h * 0.5 + 0.015),
            Vec3::new(0.05, 0.04, 0.022),
        );
    } else if style.contains("casement") {
        emit_sash_perimeter(
            mb.frame,
            dims,
            Vec3::new(0.0, 0.0, h * 0.5),
            inner_w,
            inner_h,
        );
        if inner_w > 0.75 {
            mb.frame.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, 0.0, h * 0.5),
                Vec3::new(0.034, 0.042, (inner_h - 0.064).max(0.05)),
            );
        }
        mb.glass.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, h * 0.5),
            Vec3::new(
                (inner_w - 0.06).max(0.05),
                0.014,
                (inner_h - 0.06).max(0.05),
            ),
        );
        mb.hw.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, -0.035, jamb_w + 0.06),
            Vec3::new(0.065, 0.03, 0.025),
        );
    } else if style.contains("awning") {
        emit_sash_perimeter(
            mb.frame,
            dims,
            Vec3::new(0.0, 0.015, h * 0.5),
            inner_w,
            inner_h,
        );
        mb.frame.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, h * 0.5),
            Vec3::new((inner_w - 0.064).max(0.05), 0.036, 0.028),
        );
        mb.glass.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.015, h * 0.5),
            Vec3::new(
                (inner_w - 0.06).max(0.05),
                0.014,
                (inner_h - 0.06).max(0.05),
            ),
        );
        mb.hw.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, -0.035, jamb_w + 0.05),
            Vec3::new(0.065, 0.03, 0.025),
        );
    } else {
        emit_sash_perimeter(
            mb.frame,
            dims,
            Vec3::new(0.0, 0.0, h * 0.5),
            inner_w,
            inner_h,
        );
        mb.glass.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, 0.0, h * 0.5),
            Vec3::new(
                (inner_w - 0.06).max(0.05),
                0.014,
                (inner_h - 0.06).max(0.05),
            ),
        );
    }
}

fn emit_sash_perimeter(
    frame_mb: &mut MeshBuilder,
    dims: &OpeningDims,
    center: Vec3,
    sw: f32,
    sh: f32,
) {
    let b = 0.032f32;
    let t = 0.034f32;
    let rail_w = (sw - 2.0 * b).max(0.02);
    frame_mb.push_oriented_box(
        dims.origin,
        dims.rot_z,
        Vec3::new(center.x - sw * 0.5 + b * 0.5, center.y, center.z),
        Vec3::new(b, t, sh),
    );
    frame_mb.push_oriented_box(
        dims.origin,
        dims.rot_z,
        Vec3::new(center.x + sw * 0.5 - b * 0.5, center.y, center.z),
        Vec3::new(b, t, sh),
    );
    frame_mb.push_oriented_box(
        dims.origin,
        dims.rot_z,
        Vec3::new(center.x, center.y, center.z - sh * 0.5 + b * 0.5),
        Vec3::new(rail_w, t, b),
    );
    frame_mb.push_oriented_box(
        dims.origin,
        dims.rot_z,
        Vec3::new(center.x, center.y, center.z + sh * 0.5 - b * 0.5),
        Vec3::new(rail_w, t, b),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_wall(exterior: bool) -> (WallIR, WallSegmentIR) {
        let seg = WallSegmentIR {
            seg_index: 0,
            start_m: [-2.0, 0.0],
            end_m: [2.0, 0.0],
            thickness_m: 0.15,
            height_start_m: 2.7,
            height_end_m: 2.7,
            left_angle_rad: 0.0,
            right_angle_rad: 0.0,
            exterior,
            left_finish: "Drywall".to_string(),
            right_finish: "Siding".to_string(),
            left_color: None,
            right_color: None,
            left_baseboard: false,
            right_baseboard: false,
            opening_cuts: Vec::new(),
            ..Default::default()
        };
        let wall = WallIR {
            id: "w1".to_string(),
            level_id: "lvl_0".to_string(),
            layer_id: "layer_0".to_string(),
            visible: true,
            locked: false,
            segments: vec![seg.clone()],
            custom_3d_override: None,
        };
        (wall, seg)
    }

    fn sample_opening(kind: &str, style: &str) -> OpeningIR {
        OpeningIR {
            id: format!("{kind}_{style}"),
            kind: kind.to_string(),
            host_wall_id: "w1".to_string(),
            host_seg_index: 0,
            x_local_m: 1.0,
            z_local_m: 0.9,
            width_m: 1.2,
            depth_m: 0.15,
            height_m: 1.4,
            style: style.to_string(),
            swing: String::new(),
            orientation: String::new(),
            ..Default::default()
        }
    }

    #[test]
    fn extract_opening_portal_filters_exterior_windows_and_glazed_doors() {
        let (ext_wall, ext_seg) = sample_wall(true);
        let (int_wall, int_seg) = sample_wall(false);

        let win = sample_opening("window", "double_hung");
        let portal = extract_opening_portal(&win, &ext_wall, &ext_seg, 0.0)
            .expect("exterior window emits portal");
        assert!((portal.width_m - 1.1).abs() < 1e-4);
        assert!((portal.height_m - 1.3).abs() < 1e-4);
        assert!((portal.center_m[2] - 1.6).abs() < 1e-4);

        let french = sample_opening("door", "french");
        assert!(extract_opening_portal(&french, &ext_wall, &ext_seg, 0.0).is_some());

        let solid_door = sample_opening("door", "single");
        assert!(extract_opening_portal(&solid_door, &ext_wall, &ext_seg, 0.0).is_none());

        assert!(extract_opening_portal(&win, &int_wall, &int_seg, 0.0).is_none());
    }

    fn assert_no_coplanar_axis_overlap(mb: MeshBuilder, label: &str) {
        let part = mb
            .into_part(
                "test",
                "opening",
                "lvl_0",
                "Frame",
                PartFlags::default(),
                crate::materials::trim_material(),
            )
            .expect("mesh part should have triangles");
        let tris: Vec<([f32; 3], [f32; 3], [f32; 3])> = part
            .indices
            .as_chunks::<3>()
            .0
            .iter()
            .map(|tri| {
                (
                    part.vertices[tri[0] as usize].pos,
                    part.vertices[tri[1] as usize].pos,
                    part.vertices[tri[2] as usize].pos,
                )
            })
            .collect();

        for i in 0..tris.len() {
            let (a0, a1, a2) = tris[i];
            let na = (Vec3::from(a1) - Vec3::from(a0))
                .cross(Vec3::from(a2) - Vec3::from(a0))
                .normalize_or_zero();
            for (j, &(b0, b1, b2)) in tris.iter().enumerate().skip(i + 1) {
                let nb = (Vec3::from(b1) - Vec3::from(b0))
                    .cross(Vec3::from(b2) - Vec3::from(b0))
                    .normalize_or_zero();
                if na.dot(nb) < 0.99 {
                    continue;
                }
                let plane_a = na.dot(Vec3::from(a0));
                let plane_b = na.dot(Vec3::from(b0));
                if (plane_a - plane_b).abs() > 1e-4 {
                    continue;
                }
                let (u_idx, v_idx) = if na.x.abs() > 0.9 {
                    (1, 2)
                } else if na.y.abs() > 0.9 {
                    (0, 2)
                } else {
                    (0, 1)
                };
                let (au0, au1) = (
                    a0[u_idx].min(a1[u_idx]).min(a2[u_idx]),
                    a0[u_idx].max(a1[u_idx]).max(a2[u_idx]),
                );
                let (av0, av1) = (
                    a0[v_idx].min(a1[v_idx]).min(a2[v_idx]),
                    a0[v_idx].max(a1[v_idx]).max(a2[v_idx]),
                );
                let (bu0, bu1) = (
                    b0[u_idx].min(b1[u_idx]).min(b2[u_idx]),
                    b0[u_idx].max(b1[u_idx]).max(b2[u_idx]),
                );
                let (bv0, bv1) = (
                    b0[v_idx].min(b1[v_idx]).min(b2[v_idx]),
                    b0[v_idx].max(b1[v_idx]).max(b2[v_idx]),
                );
                let overlap_u = au1.min(bu1) - au0.max(bu0);
                let overlap_v = av1.min(bv1) - av0.max(bv0);
                if overlap_u > 1e-4 && overlap_v > 1e-4 {
                    let shared = [a0, a1, a2]
                        .iter()
                        .filter(|va| {
                            [b0, b1, b2]
                                .iter()
                                .any(|vb| Vec3::from(**va).distance(Vec3::from(*vb)) < 1e-4)
                        })
                        .count();
                    assert!(
                        shared >= 2,
                        "{label}: coplanar overlap between tri {i} and tri {j} (du={overlap_u}, dv={overlap_v})"
                    );
                }
            }
        }
    }

    #[test]
    fn door_window_and_sash_frames_have_no_coplanar_corner_overlaps() {
        let dims = OpeningDims {
            origin: Vec3::ZERO,
            rot_z: 0.0,
            w: 1.2,
            h: 1.4,
            depth: 0.15,
        };

        let mut door_frame = MeshBuilder::new();
        emit_door_casing_and_jambs_with_profile(&mut door_frame, &dims, 0.036, "standard");
        assert_no_coplanar_axis_overlap(door_frame, "door_casing_and_jambs");

        let mut sash = MeshBuilder::new();
        emit_sash_perimeter(&mut sash, &dims, Vec3::new(0.0, 0.0, 0.7), 1.1, 1.3);
        assert_no_coplanar_axis_overlap(sash, "sash_perimeter");

        for style in ["double_hung", "sliding", "casement", "awning", "fixed"] {
            let win = sample_opening("window", style);
            let mut frame = MeshBuilder::new();
            let mut leaf = MeshBuilder::new();
            let mut glass = MeshBuilder::new();
            let mut hw = MeshBuilder::new();
            let mut builders = OpeningBuilders {
                frame: &mut frame,
                leaf: &mut leaf,
                glass: &mut glass,
                hw: &mut hw,
            };
            build_window(&win, &dims, &mut builders);
            assert_no_coplanar_axis_overlap(frame, &format!("window_{style}"));
        }
    }

    #[test]
    fn casing_profiles_emit_distinct_geometry() {
        let (wall, seg) = sample_wall(true);
        let mut counts = Vec::new();
        for profile in ["none", "standard", "craftsman"] {
            let mut op = sample_opening("door", "single");
            op.casing_profile = profile.to_string();
            let mut parts = Vec::new();
            emit_opening_meshes(&op, &wall, &seg, 0.0, &mut parts);
            let frame = parts
                .iter()
                .find(|p| p.sub_part == "Frame")
                .expect("frame part");
            counts.push(frame.indices.len());
        }
        assert!(counts[0] < counts[1], "none < standard casing geometry");
        assert!(
            counts[1] < counts[2],
            "standard < craftsman casing geometry"
        );
    }
}
