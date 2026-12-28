//! Wall-aware shaker cabinets, vanities, and automatic cabinet-run merging.
//!
//! Coordinate invariant in 3D local fixture space (`origin = fx.loc_m`, `rot_z = fx.rot_z_rad`):
//! - `-Y` faces forward into the room (doors, drawer fronts, countertop front overhang).
//! - `+Y` faces backward toward the host wall (backsplash, rear carcass).
//! - `-X` / `+X` are left and right ends respectively.

use glam::{Vec2, Vec3};

use crate::materials::{
    chrome_material, countertop_material, fixture_material, hardware_material, porcelain_material,
    stainless_material,
};
use crate::mesh::{MeshBuilder, MeshPart, PartFlags};
use crate::scene_ir::{
    apply_fixture_material_overrides, apply_fixture_material_overrides_any, FixtureIR,
};
use crate::sinks::{cabinet_sink_specs, push_sink_bowl, rect_world, SinkCut};

/// True when `symbol_type` uses the shaker cabinetry / vanity builder.
pub fn is_cabinet_like(symbol_type: &str) -> bool {
    matches!(
        symbol_type.to_lowercase().as_str(),
        "base_cabinet"
            | "base_drawer_cabinet"
            | "sink_base_cabinet"
            | "corner_base_cabinet"
            | "upper_cabinet"
            | "corner_upper_cabinet"
            | "tall_pantry"
            | "island_cabinet"
            | "vanity_single"
            | "vanity_double"
    )
}

#[derive(Clone)]
struct RunItem<'a> {
    fx: &'a FixtureIR,
    origin: Vec2,
    u: Vec2,
    v: Vec2,
    w: f32,
    d: f32,
    z_top: f32,
}

/// True when `symbol_type` is an L-shaped corner cabinet (`corner_base_cabinet` or `corner_upper_cabinet`).
fn is_corner_cabinet(symbol_type: &str) -> bool {
    symbol_type.to_lowercase().contains("corner")
}

/// Emit all cabinet/vanity bodies, shaker doors/drawers, basins/faucets, and merged run countertops.
pub fn emit_cabinet_meshes(
    all_fixtures: &[&FixtureIR],
    sink_cuts: &[SinkCut],
    parts: &mut Vec<MeshPart>,
) {
    let run_items: Vec<RunItem<'_>> = all_fixtures
        .iter()
        .copied()
        .filter(|fx| fx.has_countertop)
        .map(|fx| {
            let rz = fx.rot_z_rad as f32;
            let (sr, cr) = rz.sin_cos();
            RunItem {
                fx,
                origin: Vec2::new(fx.loc_m[0] as f32, fx.loc_m[1] as f32),
                u: Vec2::new(cr, sr),
                v: Vec2::new(-sr, cr),
                w: (fx.width_m as f32).max(0.10),
                d: (fx.depth_m as f32).max(0.10),
                z_top: (fx.loc_m[2] + fx.height_m) as f32,
            }
        })
        .collect();

    // Detect abutted left/right neighbors and group collinear countertop runs via union-find.
    let n = run_items.len();
    let mut left_abutted = vec![false; n];
    let mut right_abutted = vec![false; n];
    let mut parent: Vec<usize> = (0..n).collect();

    fn find(p: &mut [usize], mut x: usize) -> usize {
        while p[x] != x {
            p[x] = p[p[x]];
            x = p[x];
        }
        x
    }

    for i in 0..n {
        for j in (i + 1)..n {
            if run_items[i].fx.level_id != run_items[j].fx.level_id {
                continue;
            }
            if (run_items[i].z_top - run_items[j].z_top).abs() > 0.035 {
                continue;
            }
            let diff = run_items[j].origin - run_items[i].origin;
            let same_dir = run_items[i].u.dot(run_items[j].u) > 0.99
                && run_items[i].v.dot(run_items[j].v) > 0.99;

            if same_dir
                && !is_corner_cabinet(&run_items[i].fx.symbol_type)
                && !is_corner_cabinet(&run_items[j].fx.symbol_type)
            {
                let du = diff.dot(run_items[i].u);
                let dv = diff.dot(run_items[i].v).abs();
                let target_span = 0.5 * (run_items[i].w + run_items[j].w);
                if dv <= 0.045 && (du.abs() - target_span).abs() <= 0.035 {
                    if du > 0.0 {
                        right_abutted[i] = true;
                        left_abutted[j] = true;
                    } else {
                        left_abutted[i] = true;
                        right_abutted[j] = true;
                    }
                    let ra = find(&mut parent, i);
                    let rb = find(&mut parent, j);
                    if ra != rb {
                        parent[rb] = ra;
                    }
                }
            } else if run_items[i].u.dot(run_items[j].v).abs() > 0.95 {
                // Perpendicular L-corner touch check suppresses exposed end panel styling
                let dist_center = diff.length();
                let max_touch = 0.5 * (run_items[i].w + run_items[j].d + 0.10);
                if dist_center <= max_touch {
                    let du_i = diff.dot(run_items[i].u);
                    if du_i > 0.0 {
                        right_abutted[i] = true;
                    } else {
                        left_abutted[i] = true;
                    }
                }
            }
        }
    }

    // Group run items by root index and emit one continuous countertop + backsplash per run.
    let mut groups: std::collections::BTreeMap<usize, Vec<usize>> = Default::default();
    for idx in 0..n {
        let root = find(&mut parent, idx);
        groups.entry(root).or_default().push(idx);
    }

    for members in groups.values() {
        if members.len() == 1 && is_corner_cabinet(&run_items[members[0]].fx.symbol_type) {
            emit_corner_countertop(run_items[members[0]].fx, parts);
        } else {
            emit_merged_run_countertop(&run_items, members, sink_cuts, parts);
        }
    }

    // Emit each shaker cabinet carcass, doors/drawers, hardware, and basins.
    let mut abut_by_id: std::collections::HashMap<&str, (bool, bool)> = Default::default();
    for (idx, item) in run_items.iter().enumerate() {
        abut_by_id.insert(item.fx.id.as_str(), (left_abutted[idx], right_abutted[idx]));
    }

    for &fx in all_fixtures {
        if !is_cabinet_like(&fx.symbol_type) {
            continue;
        }
        let (l_ab, r_ab) = abut_by_id
            .get(fx.id.as_str())
            .copied()
            .unwrap_or((false, false));
        emit_single_cabinet(fx, l_ab, r_ab, sink_cuts, parts);
    }
}

fn has_countertop_override(fx: &FixtureIR) -> bool {
    fx.material_overrides.keys().any(|k| {
        k == "*"
            || k.eq_ignore_ascii_case("RunCountertop")
            || k.eq_ignore_ascii_case("CornerCountertop")
            || k.eq_ignore_ascii_case("Countertop")
    })
}

fn emit_merged_run_countertop(
    items: &[RunItem<'_>],
    members: &[usize],
    sink_cuts: &[SinkCut],
    parts: &mut Vec<MeshPart>,
) {
    let first = &items[members[0]];
    let mut u_min = f32::INFINITY;
    let mut u_max = f32::NEG_INFINITY;
    let mut v_min = f32::INFINITY;
    let mut v_max = f32::NEG_INFINITY;
    let mut z_top = first.z_top;
    let mut ct_thick = (first.fx.countertop_thickness_m as f32).clamp(0.02, 0.08);
    let mut any_backsplash = false;
    let mut all_island = true;

    for &idx in members {
        let it = &items[idx];
        let rel = it.origin - first.origin;
        let cu = rel.dot(first.u);
        let cv = rel.dot(first.v);
        let oh = (it.fx.countertop_overhang_m as f32).max(0.0);
        let end_oh = if members.len() == 1 { oh * 0.35 } else { 0.012 };
        u_min = u_min.min(cu - it.w * 0.5 - end_oh);
        u_max = u_max.max(cu + it.w * 0.5 + end_oh);
        v_min = v_min.min(cv - it.d * 0.5 - oh);
        v_max = v_max.max(cv + it.d * 0.5);
        z_top = z_top.max(it.z_top);
        ct_thick = ct_thick.max((it.fx.countertop_thickness_m as f32).clamp(0.02, 0.08));
        if it.fx.has_backsplash {
            any_backsplash = true;
        }
        if !it.fx.symbol_type.contains("island") {
            all_island = false;
        }
    }

    let span_u = (u_max - u_min).max(0.08);
    let span_v = (v_max - v_min).max(0.08);
    let center_xy =
        first.origin + first.u * (0.5 * (u_min + u_max)) + first.v * (0.5 * (v_min + v_max));
    let rot_z = first.u.y.atan2(first.u.x);

    // Sink openings whose centers fall inside this run are cut through the slab.
    let (u_lo, u_hi) = (u_min - 0.01, u_max + 0.01);
    let (v_lo, v_hi) = (v_min - 0.01, v_max + 0.01);
    let holes: Vec<Vec<[f64; 2]>> = sink_cuts
        .iter()
        .filter(|cut| {
            let rel = cut.center - first.origin;
            let (cu, cv) = (rel.dot(first.u), rel.dot(first.v));
            cu >= u_lo && cu <= u_hi && cv >= v_lo && cv <= v_hi
        })
        .map(SinkCut::corners)
        .collect();

    let mut ct_mb = MeshBuilder::new();
    if holes.is_empty() {
        ct_mb.push_beveled_box(
            Vec3::new(center_xy.x, center_xy.y, z_top - ct_thick * 0.5),
            rot_z,
            Vec3::ZERO,
            Vec3::new(span_u, span_v, ct_thick),
            0.004,
        );
    } else {
        let outer = rect_world(center_xy, rot_z, span_u, span_v);
        ct_mb.push_extruded_polygon(&outer, &holes, z_top - ct_thick, z_top);
    }

    if any_backsplash && !all_island {
        let bs_h = 0.10f32;
        let bs_d = 0.020f32;
        let bs_xy =
            first.origin + first.u * (0.5 * (u_min + u_max)) + first.v * (v_max - bs_d * 0.5);
        ct_mb.push_oriented_box(
            Vec3::new(bs_xy.x, bs_xy.y, z_top + bs_h * 0.5),
            rot_z,
            Vec3::ZERO,
            Vec3::new(span_u, bs_d, bs_h),
        );
    }

    let base_fx = members
        .iter()
        .map(|&idx| items[idx].fx)
        .find(|fx| fx.countertop_color.is_some())
        .or_else(|| {
            members.iter().map(|&idx| items[idx].fx).find(|fx| {
                let mat = fx.countertop_material.trim();
                !mat.is_empty() && !mat.eq_ignore_ascii_case("quartz")
            })
        })
        .unwrap_or(first.fx);

    let mut ct_mat = countertop_material(&base_fx.countertop_material, base_fx.countertop_color);
    for &idx in members {
        let member_fx = items[idx].fx;
        if has_countertop_override(member_fx) {
            apply_fixture_material_overrides_any(
                member_fx,
                &["Countertop", "CornerCountertop", "RunCountertop"],
                &mut ct_mat,
            );
        }
    }
    if let Some(p) = ct_mb.into_part(
        &first.fx.id,
        "fixture",
        &first.fx.level_id,
        "RunCountertop",
        PartFlags::default(),
        ct_mat,
    ) {
        parts.push(p);
    }
}

fn emit_corner_countertop(fx: &FixtureIR, parts: &mut Vec<MeshPart>) {
    let origin = Vec3::new(fx.loc_m[0] as f32, fx.loc_m[1] as f32, fx.loc_m[2] as f32);
    let rot_z = fx.rot_z_rad as f32;
    let w = (fx.width_m as f32).max(0.15);
    let d = (fx.depth_m as f32).max(0.15);
    let z_top = (fx.loc_m[2] + fx.height_m) as f32;
    let ct_thick = (fx.countertop_thickness_m as f32).clamp(0.02, 0.08);
    let oh = (fx.countertop_overhang_m as f32).max(0.0);

    // Match 2D `_corner_poly(w, d, 24" + overhang)` in local 3D frame:
    // back walls at `-X` and `+Y`, inside notch facing `(+X, -Y)`.
    let arm_d = 0.6096f32.min(w - 0.05).min(d - 0.05).max(0.28);
    let arm_ct = (arm_d + oh).min(w - 0.04).min(d - 0.04);
    let local_pts = [
        (-w * 0.5, d * 0.5),
        (-w * 0.5, -d * 0.5),
        (-w * 0.5 + arm_ct, -d * 0.5),
        (-w * 0.5 + arm_ct, d * 0.5 - arm_ct),
        (w * 0.5, d * 0.5 - arm_ct),
        (w * 0.5, d * 0.5),
    ];
    let (sr, cr) = rot_z.sin_cos();
    let world_pts: Vec<[f64; 2]> = local_pts
        .iter()
        .map(|&(lx, ly)| {
            [
                (origin.x + lx * cr - ly * sr) as f64,
                (origin.y + lx * sr + ly * cr) as f64,
            ]
        })
        .collect();

    let mut ct_mb = MeshBuilder::new();
    ct_mb.push_extruded_polygon(&world_pts, &[], z_top - ct_thick, z_top);

    if fx.has_backsplash {
        let bs_h = 0.10f32;
        let bs_d = 0.020f32;
        // Backsplash along +Y rear wall
        ct_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, d * 0.5 - bs_d * 0.5, z_top + bs_h * 0.5),
            Vec3::new(w, bs_d, bs_h),
        );
        // Backsplash along -X side wall (non-overlapping with +Y strip)
        let bs2_len = (d - bs_d).max(0.05);
        ct_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(-w * 0.5 + bs_d * 0.5, -bs_d * 0.5, z_top + bs_h * 0.5),
            Vec3::new(bs_d, bs2_len, bs_h),
        );
    }

    let mut corner_ct_mat = countertop_material(&fx.countertop_material, fx.countertop_color);
    apply_fixture_material_overrides_any(
        fx,
        &["Countertop", "RunCountertop", "CornerCountertop"],
        &mut corner_ct_mat,
    );
    if let Some(p) = ct_mb.into_part(
        &fx.id,
        "fixture",
        &fx.level_id,
        "CornerCountertop",
        PartFlags::default(),
        corner_ct_mat,
    ) {
        parts.push(p);
    }
}

fn emit_single_cabinet(
    fx: &FixtureIR,
    left_abutted: bool,
    right_abutted: bool,
    sink_cuts: &[SinkCut],
    parts: &mut Vec<MeshPart>,
) {
    let mut body_mb = MeshBuilder::new();
    let mut doors_mb = MeshBuilder::new();
    let mut hw_mb = MeshBuilder::new();
    let mut basin_mb = MeshBuilder::new();
    let mut chrome_mb = MeshBuilder::new();

    let origin = Vec3::new(fx.loc_m[0] as f32, fx.loc_m[1] as f32, fx.loc_m[2] as f32);
    let rot_z = fx.rot_z_rad as f32;
    let w = (fx.width_m as f32).max(0.15);
    let d = (fx.depth_m as f32).max(0.15);
    let h = (fx.height_m as f32).max(0.20);
    let sym = fx.symbol_type.to_lowercase();

    let is_upper = sym.contains("upper");
    let is_corner = sym.contains("corner");
    let is_island = sym.contains("island");
    let ct_thick = if fx.has_countertop {
        (fx.countertop_thickness_m as f32).clamp(0.02, 0.08)
    } else {
        0.0
    };
    let toe_h = if is_upper {
        0.0
    } else {
        (0.10f32).min(h * 0.16)
    };
    let box_h = (h - ct_thick - toe_h).max(0.12);
    let box_cz = toe_h + box_h * 0.5;

    if is_corner {
        // L-shaped corner carcass flush to -X and +Y walls, matching 2D 24"/12" arm depth
        let default_arm = if is_upper { 0.3048f32 } else { 0.6096f32 };
        let arm_d = default_arm.min(w - 0.05).min(d - 0.05).max(0.20);
        let rem_d = (d - arm_d).max(0.05);
        let (sr, cr) = rot_z.sin_cos();

        body_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(0.0, d * 0.5 - arm_d * 0.5, box_cz),
            Vec3::new(w, arm_d, box_h),
        );
        body_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(-w * 0.5 + arm_d * 0.5, -d * 0.5 + rem_d * 0.5, box_cz),
            Vec3::new(arm_d, rem_d, box_h),
        );
        if toe_h > 0.0 {
            let kick_d = (arm_d - 0.04).max(0.08);
            body_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, d * 0.5 - arm_d * 0.5 + 0.015, toe_h * 0.5),
                Vec3::new((w - 0.02).max(0.08), kick_d, toe_h),
            );
            let kick_rem = (d - arm_d + 0.02).max(0.05);
            body_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(
                    -w * 0.5 + arm_d * 0.5 - 0.015,
                    -d * 0.5 + kick_rem * 0.5,
                    toe_h * 0.5,
                ),
                Vec3::new(kick_d, kick_rem, toe_h),
            );
        }

        // Shaker doors along both inside-corner faces (+Y arm facing -Y, -X arm facing +X)
        let rem_w = (w - arm_d).max(0.16);
        let d1_x = -w * 0.5 + arm_d + rem_w * 0.5;
        let d1_y = d * 0.5 - arm_d - 0.010;
        push_shaker_door(
            &mut doors_mb,
            &mut hw_mb,
            origin,
            rot_z,
            Vec3::new(d1_x, d1_y, box_cz),
            (rem_w - 0.025).max(0.14),
            box_h - 0.02,
            false,
        );

        let d2_lx = -w * 0.5 + arm_d + 0.010;
        let d2_ly = -d * 0.5 + rem_d * 0.5;
        let door2_orig = Vec3::new(
            origin.x + d2_lx * cr - d2_ly * sr,
            origin.y + d2_lx * sr + d2_ly * cr,
            origin.z,
        );
        push_shaker_door(
            &mut doors_mb,
            &mut hw_mb,
            door2_orig,
            rot_z + std::f32::consts::FRAC_PI_2,
            Vec3::new(0.0, 0.0, box_cz),
            (rem_d - 0.025).max(0.14),
            box_h - 0.02,
            true,
        );
    } else {
        if toe_h > 0.0 {
            body_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, 0.03, toe_h * 0.5),
                Vec3::new((w - 0.02).max(0.08), (d - 0.06).max(0.08), toe_h),
            );
        }
        let (sr0, cr0) = rot_z.sin_cos();
        let body_center = Vec2::new(origin.x, origin.y);
        let body_cuts: Vec<Vec<[f64; 2]>> = sink_cuts
            .iter()
            .filter(|cut| {
                let rel = cut.center - body_center;
                let lx = rel.x * cr0 + rel.y * sr0;
                let ly = -rel.x * sr0 + rel.y * cr0;
                lx.abs() <= w * 0.5 && ly.abs() <= d * 0.5
            })
            .map(SinkCut::corners)
            .collect();
        if body_cuts.is_empty() {
            body_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(0.0, 0.0, box_cz),
                Vec3::new(w, d, box_h),
            );
        } else {
            // Open the carcass top so the sink bowl is visible through the countertop cutout.
            let outer = rect_world(body_center, rot_z, w, d);
            body_mb.push_extruded_polygon(
                &outer,
                &body_cuts,
                origin.z + toe_h,
                origin.z + toe_h + box_h,
            );
        }

        // Exposed shaker end panels on un-abutted left (-X) and right (+X) ends
        if !left_abutted {
            body_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(-w * 0.5 - 0.006, 0.0, box_cz),
                Vec3::new(0.012, d - 0.02, box_h - 0.02),
            );
        }
        if !right_abutted {
            body_mb.push_oriented_box(
                origin,
                rot_z,
                Vec3::new(w * 0.5 + 0.006, 0.0, box_cz),
                Vec3::new(0.012, d - 0.02, box_h - 0.02),
            );
        }

        let front_y = -d * 0.5 - 0.010;
        if sym == "base_drawer_cabinet" {
            let dh = (box_h - 0.03) / 3.0;
            for r in 0..3 {
                let dz = toe_h + 0.01 + (r as f32 + 0.5) * dh;
                push_shaker_drawer(
                    &mut doors_mb,
                    &mut hw_mb,
                    origin,
                    rot_z,
                    Vec3::new(0.0, front_y, dz),
                    w - 0.02,
                    dh - 0.012,
                );
            }
        } else if is_upper {
            let cols = if w >= 0.65 { 2 } else { 1 };
            let dw = (w - 0.02) / (cols as f32);
            for c in 0..cols {
                let dx = -w * 0.5 + 0.01 + (c as f32 + 0.5) * dw;
                push_shaker_door(
                    &mut doors_mb,
                    &mut hw_mb,
                    origin,
                    rot_z,
                    Vec3::new(dx, front_y, box_cz),
                    dw - 0.010,
                    box_h - 0.02,
                    c == 0 && cols == 2,
                );
            }
        } else if sym == "tall_pantry" {
            let lower_h = box_h * 0.42;
            let upper_h = box_h - lower_h - 0.02;
            let cols = if w >= 0.72 { 2 } else { 1 };
            let dw = (w - 0.02) / (cols as f32);
            for c in 0..cols {
                let dx = -w * 0.5 + 0.01 + (c as f32 + 0.5) * dw;
                push_shaker_door(
                    &mut doors_mb,
                    &mut hw_mb,
                    origin,
                    rot_z,
                    Vec3::new(dx, front_y, toe_h + lower_h * 0.5),
                    dw - 0.01,
                    lower_h - 0.01,
                    c == 0 && cols == 2,
                );
                push_shaker_door(
                    &mut doors_mb,
                    &mut hw_mb,
                    origin,
                    rot_z,
                    Vec3::new(dx, front_y, toe_h + lower_h + 0.015 + upper_h * 0.5),
                    dw - 0.01,
                    upper_h - 0.01,
                    c == 0 && cols == 2,
                );
            }
        } else {
            // Base / sink base / island / vanity: upper drawer(s) + lower doors
            let top_h = (0.16f32).min(box_h * 0.25);
            let door_h = (box_h - top_h - 0.02).max(0.10);
            let door_cz = toe_h + door_h * 0.5 + 0.008;
            let top_cz = toe_h + door_h + 0.016 + top_h * 0.5;
            let cols = if w >= 1.15 {
                3
            } else if w >= 0.58 {
                2
            } else {
                1
            };
            let dw = (w - 0.02) / (cols as f32);
            for c in 0..cols {
                let dx = -w * 0.5 + 0.01 + (c as f32 + 0.5) * dw;
                push_shaker_drawer(
                    &mut doors_mb,
                    &mut hw_mb,
                    origin,
                    rot_z,
                    Vec3::new(dx, front_y, top_cz),
                    dw - 0.010,
                    top_h - 0.010,
                );
                push_shaker_door(
                    &mut doors_mb,
                    &mut hw_mb,
                    origin,
                    rot_z,
                    Vec3::new(dx, front_y, door_cz),
                    dw - 0.010,
                    door_h,
                    c % 2 == 0,
                );
            }
            if is_island {
                // Decorative shaker panel across island rear (+Y)
                let back_y = d * 0.5 + 0.008;
                body_mb.push_oriented_box(
                    origin,
                    rot_z,
                    Vec3::new(0.0, back_y, box_cz),
                    Vec3::new(w - 0.03, 0.014, box_h - 0.03),
                );
            }
        }
    }

    // Real sink bowls (sloped walls + floor + rim) with chrome drains and gooseneck faucets
    for spec in cabinet_sink_specs(&sym, w, d) {
        let floor = push_sink_bowl(
            &mut basin_mb,
            origin,
            rot_z,
            Vec2::new(spec.lx, spec.ly),
            h,
            spec.w,
            spec.d,
            spec.depth,
        );
        chrome_mb.push_cylinder(
            origin,
            rot_z,
            Vec3::new(floor.x, floor.y, floor.z),
            [0.030, 0.030],
            0.005,
            12,
        );
        let back_y = spec.ly + spec.d * 0.5;
        chrome_mb.push_cylinder(
            origin,
            rot_z,
            Vec3::new(spec.lx, back_y + 0.035, h),
            [0.016, 0.014],
            0.18,
            12,
        );
        chrome_mb.push_oriented_box(
            origin,
            rot_z,
            Vec3::new(spec.lx, back_y - 0.02, h + 0.17),
            Vec3::new(0.022, 0.13, 0.022),
        );
    }

    let flags = PartFlags::default();
    let mut body_mat = fixture_material(&fx.symbol_type, fx.fill_color);
    apply_fixture_material_overrides_any(fx, &["Body", "Carcass", "CabinetBody"], &mut body_mat);
    if let Some(p) = body_mb.into_part(
        &fx.id,
        "fixture",
        &fx.level_id,
        "CabinetBody",
        flags,
        body_mat,
    ) {
        parts.push(p);
    }
    let mut doors_mat = fixture_material(&fx.symbol_type, fx.fill_color);
    apply_fixture_material_overrides_any(
        fx,
        &["Body", "Carcass", "CabinetBody", "Doors"],
        &mut doors_mat,
    );
    if let Some(p) = doors_mb.into_part(&fx.id, "fixture", &fx.level_id, "Doors", flags, doors_mat)
    {
        parts.push(p);
    }
    let mut hw_mat = hardware_material();
    apply_fixture_material_overrides(fx, "Hardware", &mut hw_mat);
    if let Some(p) = hw_mb.into_part(&fx.id, "fixture", &fx.level_id, "Hardware", flags, hw_mat) {
        parts.push(p);
    }
    let mut basin_mat = if sym.contains("sink_base") {
        stainless_material(None)
    } else {
        porcelain_material(None)
    };
    apply_fixture_material_overrides(fx, "Basin", &mut basin_mat);
    if let Some(p) = basin_mb.into_part(&fx.id, "fixture", &fx.level_id, "Basin", flags, basin_mat)
    {
        parts.push(p);
    }
    let mut faucet_mat = chrome_material();
    apply_fixture_material_overrides(fx, "Faucet", &mut faucet_mat);
    if let Some(p) =
        chrome_mb.into_part(&fx.id, "fixture", &fx.level_id, "Faucet", flags, faucet_mat)
    {
        parts.push(p);
    }
}

#[allow(clippy::too_many_arguments)]
fn push_shaker_door(
    mb: &mut MeshBuilder,
    hw_mb: &mut MeshBuilder,
    origin: Vec3,
    rot_z: f32,
    center: Vec3,
    w: f32,
    h: f32,
    pull_right: bool,
) {
    let t = 0.018f32;
    let frame = 0.045f32.min(w * 0.22).min(h * 0.2);
    // Shaker stiles & rails + recessed panel
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(-w * 0.5 + frame * 0.5, 0.0, 0.0),
        Vec3::new(frame, t, h),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(w * 0.5 - frame * 0.5, 0.0, 0.0),
        Vec3::new(frame, t, h),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, 0.0, -h * 0.5 + frame * 0.5),
        Vec3::new((w - 2.0 * frame).max(0.02), t, frame),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, 0.0, h * 0.5 - frame * 0.5),
        Vec3::new((w - 2.0 * frame).max(0.02), t, frame),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, 0.004, 0.0),
        Vec3::new(
            (w - 2.0 * frame).max(0.02),
            0.010,
            (h - 2.0 * frame).max(0.02),
        ),
    );

    let px = if pull_right {
        w * 0.5 - frame * 0.65
    } else {
        -w * 0.5 + frame * 0.65
    };
    hw_mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(px, -0.020, h * 0.22),
        Vec3::new(0.014, 0.022, (h * 0.28).clamp(0.08, 0.16)),
    );
}

fn push_shaker_drawer(
    mb: &mut MeshBuilder,
    hw_mb: &mut MeshBuilder,
    origin: Vec3,
    rot_z: f32,
    center: Vec3,
    w: f32,
    h: f32,
) {
    let t = 0.018f32;
    let b = 0.032f32.min(w * 0.15).min(h * 0.25);
    let inner_w = (w - 2.0 * b).max(0.02);
    let inner_h = (h - 2.0 * b).max(0.02);
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, 0.004, 0.0),
        Vec3::new(inner_w, 0.010, inner_h),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(-w * 0.5 + b * 0.5, 0.0, 0.0),
        Vec3::new(b, t, h),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(w * 0.5 - b * 0.5, 0.0, 0.0),
        Vec3::new(b, t, h),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, 0.0, h * 0.5 - b * 0.5),
        Vec3::new(inner_w, t, b),
    );
    mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, 0.0, -h * 0.5 + b * 0.5),
        Vec3::new(inner_w, t, b),
    );
    hw_mb.push_oriented_box(
        origin,
        rot_z,
        center + Vec3::new(0.0, -0.020, 0.0),
        Vec3::new((w * 0.36).clamp(0.09, 0.22), 0.022, 0.014),
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::mesh::PartFlags;

    fn assert_no_coplanar_axis_overlap(mb: MeshBuilder, label: &str) {
        let part = mb
            .into_part(
                "test",
                "cabinet",
                "lvl_0",
                "Front",
                PartFlags::default(),
                fixture_material("base_cabinet", None),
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
                // Project axis-aligned face vertices onto their two tangent axes.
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
                    // Two triangles forming the same box face share a diagonal (2+ common vertices).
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
    fn shaker_drawer_has_no_coplanar_corner_overlaps() {
        let mut mb = MeshBuilder::new();
        let mut hw_mb = MeshBuilder::new();
        push_shaker_drawer(
            &mut mb,
            &mut hw_mb,
            Vec3::ZERO,
            0.0,
            Vec3::new(0.0, 0.0, 0.7),
            0.60,
            0.18,
        );
        assert_no_coplanar_axis_overlap(mb, "shaker_drawer");
    }

    #[test]
    fn cabinet_material_overrides_apply_aliases_doors_and_run_members() {
        use crate::mesh::MaterialStyle;
        use crate::scene_ir::{apply_material_override, MaterialOverrideIR};
        use std::collections::HashMap;

        let make_cab = |id: &str, x: f64, sym: &str| FixtureIR {
            id: id.to_string(),
            level_id: "lvl_0".to_string(),
            symbol_type: sym.to_string(),
            category: "kitchen_cabinet".to_string(),
            loc_m: [x, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.76,
            depth_m: 0.61,
            height_m: 0.876,
            has_countertop: true,
            countertop_overhang_m: 0.038,
            countertop_thickness_m: 0.038,
            countertop_material: "quartz".to_string(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        };

        // 1. Legacy "Body" + wildcard "*" shouldn't be clobbered by "*", and "Doors" overrides only Doors.
        let mut cab1 = make_cab("c1", 0.0, "base_cabinet");
        cab1.material_overrides.insert(
            "*".to_string(),
            MaterialOverrideIR {
                color: Some([0.1, 0.1, 0.1]),
                ..Default::default()
            },
        );
        cab1.material_overrides.insert(
            "Body".to_string(),
            MaterialOverrideIR {
                color: Some([0.8, 0.2, 0.1]),
                ..Default::default()
            },
        );
        cab1.material_overrides.insert(
            "Doors".to_string(),
            MaterialOverrideIR {
                color: Some([0.1, 0.6, 0.2]),
                ..Default::default()
            },
        );

        // 2. Second cabinet in merged run supplies countertop override.
        let mut cab2 = make_cab("c2", 0.76, "base_cabinet");
        cab2.countertop_material = "granite".to_string();
        cab2.material_overrides.insert(
            "RunCountertop".to_string(),
            MaterialOverrideIR {
                color: Some([0.2, 0.3, 0.9]),
                ..Default::default()
            },
        );

        // 3. Corner cabinet accepts RunCountertop alias onto CornerCountertop.
        let mut corner = make_cab("c3", 3.0, "corner_base_cabinet");
        corner.width_m = 0.9144;
        corner.depth_m = 0.9144;
        corner.material_overrides.insert(
            "RunCountertop".to_string(),
            MaterialOverrideIR {
                color: Some([0.7, 0.7, 0.1]),
                ..Default::default()
            },
        );

        let all = [&cab1, &cab2, &corner];
        let mut parts = Vec::new();
        emit_cabinet_meshes(&all, &[], &mut parts);

        let c1_body = parts
            .iter()
            .find(|p| p.entity_id == "c1" && p.sub_part == "CabinetBody")
            .expect("CabinetBody");
        let c1_doors = parts
            .iter()
            .find(|p| p.entity_id == "c1" && p.sub_part == "Doors")
            .expect("Doors");
        assert!((c1_body.material.base_color[0] - 0.8).abs() < 1e-4);
        assert!((c1_doors.material.base_color[1] - 0.6).abs() < 1e-4);

        let run_ct = parts
            .iter()
            .find(|p| p.sub_part == "RunCountertop")
            .expect("RunCountertop");
        assert!((run_ct.material.base_color[2] - 0.9).abs() < 1e-4);

        let corner_ct = parts
            .iter()
            .find(|p| p.entity_id == "c3" && p.sub_part == "CornerCountertop")
            .expect("CornerCountertop");
        assert!((corner_ct.material.base_color[0] - 0.7).abs() < 1e-4);

        // 4. Procedural style override clears stale albedo_texture when no new texture_id is provided.
        let mut mat = fixture_material("base_cabinet", None);
        mat.albedo_texture = Some("old_tex".to_string());
        mat.albedo_texture_is_tinted = true;
        apply_material_override(
            &mut mat,
            &MaterialOverrideIR {
                style: Some("wood_fine".to_string()),
                ..Default::default()
            },
        );
        assert_eq!(mat.style, MaterialStyle::WoodFine);
        assert!(mat.albedo_texture.is_none());
        assert!(!mat.albedo_texture_is_tinted);
    }
}
