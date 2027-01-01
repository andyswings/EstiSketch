//! Procedural 3D architectural mesh generator converting [`SceneState`] to [`BuiltSceneMesh`].

use std::collections::{BTreeMap, HashMap};

use glam::{Vec2, Vec3};

use crate::assets::AssetLibrary;
use crate::cabinets::{emit_cabinet_meshes, is_cabinet_like};
use crate::engine::SceneState;
use crate::fixtures::emit_procedural_fixture;
use crate::materials::{
    beam_material, cable_metal_material, ceiling_material, ceiling_material_for_pattern,
    column_material, concrete_material, exposed_wall_backing_material, floor_material,
    framing_lumber_material, glass_material, is_bare_studs_finish, railing_custom_material,
    railing_material, roof_material, stair_tread_material, trim_material, trim_material_with_color,
    wall_finish_material, wall_tile_material,
};
use crate::mesh::{
    BuiltSceneMesh, LevelBounds, LightPortal, MaterialDef, MaterialStyle, MeshBuilder, MeshPart,
    PartFlags,
};
use crate::openings::{emit_opening_meshes, extract_opening_portal};
use crate::scene_ir::{
    BeamIR, ColumnIR, FixtureIR, FooterIR, FramingMemberIR, LevelIR, RailingIR, RimBandIR, RoofIR,
    RoomIR, StairIR, WallIR, WallSegmentIR,
};
use crate::sinks::{fixture_sink_cuts, SinkCut};

/// Build all structural and architectural 3D meshes from a validated [`SceneState`].
pub fn build_scene_mesh(state: &SceneState) -> BuiltSceneMesh {
    build_scene_mesh_with_assets(state, None)
}

/// Build all structural and architectural 3D meshes, resolving curated/custom `.glb` assets via `assets`.
pub fn build_scene_mesh_with_assets(
    state: &SceneState,
    mut assets: Option<&mut AssetLibrary>,
) -> BuiltSceneMesh {
    let mut parts: Vec<MeshPart> = Vec::new();
    let mut portals: Vec<LightPortal> = Vec::new();
    let level_by_id: HashMap<&str, &LevelIR> =
        state.levels.values().map(|l| (l.id.as_str(), l)).collect();

    let mut ext_finish_name = String::new();
    for wall in state.walls.values() {
        for seg in &wall.segments {
            if seg.exterior && !seg.right_finish.is_empty() {
                ext_finish_name = seg.right_finish.clone();
                break;
            }
        }
        if !ext_finish_name.is_empty() {
            break;
        }
    }
    if ext_finish_name.is_empty() {
        ext_finish_name = "Siding".to_string();
    }

    let mut segment_owner: HashMap<WallSegmentGeomKey<'_>, (&str, usize, usize)> = HashMap::new();
    for wall in state.walls.values() {
        if !wall.visible {
            continue;
        }
        let z_base = level_by_id
            .get(wall.level_id.as_str())
            .map_or(0.0, |l| l.elevation_m as f32);
        for (seg_idx, seg) in wall.segments.iter().enumerate() {
            let Some(key) = wall_segment_geom_key(&wall.level_id, z_base, seg) else {
                continue;
            };
            let cuts_len = seg.opening_cuts.len();
            segment_owner
                .entry(key)
                .and_modify(|cur| {
                    // Prefer the segment with more opening cuts, then lexicographically first ID.
                    if cuts_len > cur.2
                        || (cuts_len == cur.2 && (wall.id.as_str(), seg_idx) < (cur.0, cur.1))
                    {
                        *cur = (wall.id.as_str(), seg_idx, cuts_len);
                    }
                })
                .or_insert((wall.id.as_str(), seg_idx, cuts_len));
        }
    }

    for wall in state.walls.values() {
        if !wall.visible {
            continue;
        }
        let z_base = level_by_id
            .get(wall.level_id.as_str())
            .map_or(0.0, |l| l.elevation_m as f32);
        emit_wall_meshes(wall, z_base, &segment_owner, &mut parts);
    }

    for opening in state.openings.values() {
        if let Some(wall) = state.walls.get(&opening.host_wall_id) {
            if !wall.visible {
                continue;
            }
            if let Some(seg) = wall.segments.get(opening.host_seg_index) {
                let z_base = level_by_id
                    .get(wall.level_id.as_str())
                    .map_or(0.0, |l| l.elevation_m as f32);
                emit_opening_meshes(opening, wall, seg, z_base, &mut parts);
                if let Some(portal) = extract_opening_portal(opening, wall, seg, z_base) {
                    portals.push(portal);
                }
            }
        }
    }

    for room in state.rooms.values() {
        emit_room_meshes(room, &mut parts);
    }

    for roof in state.roofs.values() {
        emit_roof_meshes(roof, &ext_finish_name, &mut parts);
    }

    for footer in state.footers.values() {
        emit_footer_mesh(footer, &mut parts);
    }

    for rim in state.rim_bands.values() {
        emit_rim_band_mesh(rim, &ext_finish_name, &mut parts);
    }

    for stair in state.stairs.values() {
        emit_stair_meshes(stair, &mut parts);
    }

    // Separate `.glb` manifest assets from procedural fixtures; cabinets always participate in runs.
    let mut run_eligible_fixtures: Vec<&FixtureIR> = Vec::new();
    let mut non_cabinet_procedural: Vec<&FixtureIR> = Vec::new();
    for fx in state.fixtures.values() {
        if is_cabinet_like(&fx.symbol_type) {
            run_eligible_fixtures.push(fx);
            continue;
        }
        if let Some(lib) = assets.as_deref_mut() {
            if let Some(mut loaded_parts) = lib.instantiate_fixture_parts(fx) {
                parts.append(&mut loaded_parts);
                if fx.has_countertop {
                    run_eligible_fixtures.push(fx);
                }
                continue;
            }
        }
        if fx.has_countertop {
            run_eligible_fixtures.push(fx);
        }
        non_cabinet_procedural.push(fx);
    }

    let sink_cuts: Vec<SinkCut> = state
        .fixtures
        .values()
        .flat_map(fixture_sink_cuts)
        .collect();
    emit_cabinet_meshes(&run_eligible_fixtures, &sink_cuts, &mut parts);
    for fx in non_cabinet_procedural {
        emit_procedural_fixture(fx, &mut parts);
    }

    for col in state.columns.values() {
        emit_column_meshes(col, &mut parts);
    }

    for beam in state.beams.values() {
        emit_beam_meshes(beam, &mut parts);
    }

    for rail in state.railings.values() {
        emit_railing_meshes(rail, &mut parts);
    }

    for member in state.framing_members.values() {
        if let Some(p) = mesh_framing_member(member) {
            parts.push(p);
        }
    }

    // Custom `.glb` assets from Sketch / Blender sync (graceful beveled box fallback if missing)
    for item in state.custom_assets.values() {
        let loaded = match assets.as_deref() {
            Some(lib) => lib.instantiate_custom_asset(item),
            None => AssetLibrary::default().instantiate_custom_asset(item),
        };
        if let Ok(mut loaded_parts) = loaded {
            parts.append(&mut loaded_parts);
            continue;
        }
        let mut fallback = MeshBuilder::new();
        fallback.push_beveled_box(
            Vec3::new(
                item.loc_m[0] as f32,
                item.loc_m[1] as f32,
                item.loc_m[2] as f32 + 0.5,
            ),
            item.rot_z_rad as f32,
            Vec3::ZERO,
            Vec3::new(
                (item.scale[0] as f32).abs().max(0.2),
                (item.scale[1] as f32).abs().max(0.2),
                (item.scale[2] as f32).abs().max(0.2),
            ),
            0.02,
        );
        if let Some(p) = fallback.into_part(
            &item.id,
            "custom_asset",
            "",
            "Fallback",
            PartFlags::default(),
            concrete_material(),
        ) {
            parts.push(p);
        }
    }

    let mut levels: Vec<LevelBounds> = state
        .levels
        .values()
        .map(|l| LevelBounds {
            id: l.id.clone(),
            name: l.name.clone(),
            elevation_m: l.elevation_m as f32,
            top_z_m: (l.elevation_m + l.height_m) as f32,
        })
        .collect();
    levels.sort_by(|a, b| a.elevation_m.total_cmp(&b.elevation_m));

    let mut built = BuiltSceneMesh {
        parts,
        bounds_min: [0.0; 3],
        bounds_max: [0.0; 3],
        levels,
        portals,
    };
    built.recompute_bounds();
    built
}

struct MiterProfile {
    s_l0: f32,
    s_l1: f32,
    s_r0: f32,
    s_r1: f32,
}

fn segment_miter_profile(seg: &WallSegmentIR, len: f32) -> MiterProfile {
    let half_t = seg.thickness_m as f32 * 0.5;
    let max_shear = 4.0 * half_t;
    // Center the wall symmetrically across [-T/2, +T/2] around its 2D centerline:
    // left face (-n * T/2) and right face (+n * T/2) receive opposite half-shears.
    let half_shear_l = ((seg.left_angle_rad as f32).tan() * half_t).clamp(-max_shear, max_shear);
    let half_shear_r = ((seg.right_angle_rad as f32).tan() * half_t).clamp(-max_shear, max_shear);

    let mut u_l0 = -half_shear_l;
    let mut u_l1 = len - half_shear_r;
    if u_l1 - u_l0 <= 1e-4 {
        u_l0 = 0.0;
        u_l1 = len;
    }
    let mut u_r0 = half_shear_l;
    let mut u_r1 = len + half_shear_r;
    if u_r1 - u_r0 <= 1e-4 {
        u_r0 = 0.0;
        u_r1 = len;
    }
    MiterProfile {
        s_l0: u_l0,
        s_l1: u_l1,
        s_r0: u_r0,
        s_r1: u_r1,
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
struct WallSegmentGeomKey<'a> {
    level_id: &'a str,
    z_base_mm: i64,
    corners_mm: [(i64, i64, i64); 4],
}

fn quantize_mm(value_m: f32) -> i64 {
    (value_m * 1000.0).round() as i64
}

/// Canonical geometric key (quantized to integer millimeters) for deduplicating
/// coincident wall segments regardless of draw direction.
fn wall_segment_geom_key<'a>(
    level_id: &'a str,
    z_base: f32,
    seg: &WallSegmentIR,
) -> Option<WallSegmentGeomKey<'a>> {
    let p0 = Vec2::new(seg.start_m[0] as f32, seg.start_m[1] as f32);
    let p1 = Vec2::new(seg.end_m[0] as f32, seg.end_m[1] as f32);
    let delta = p1 - p0;
    let len = delta.length();
    if len <= 1e-4 {
        return None;
    }
    let d = delta / len;
    let n = Vec2::new(-d.y, d.x);
    let thick = seg.thickness_m.max(0.02) as f32;
    let half_t = thick * 0.5;
    let h0 = (seg.height_start_m as f32).max(0.05);
    let h1 = (seg.height_end_m as f32).max(0.05);
    let miter = segment_miter_profile(seg, len);

    let l0 = p0 + d * miter.s_l0 - n * half_t;
    let l1 = p0 + d * miter.s_l1 - n * half_t;
    let r0 = p0 + d * miter.s_r0 + n * half_t;
    let r1 = p0 + d * miter.s_r1 + n * half_t;

    let mut corners_mm = [
        (quantize_mm(l0.x), quantize_mm(l0.y), quantize_mm(h0)),
        (quantize_mm(l1.x), quantize_mm(l1.y), quantize_mm(h1)),
        (quantize_mm(r0.x), quantize_mm(r0.y), quantize_mm(h0)),
        (quantize_mm(r1.x), quantize_mm(r1.y), quantize_mm(h1)),
    ];
    corners_mm.sort_unstable();

    Some(WallSegmentGeomKey {
        level_id,
        z_base_mm: quantize_mm(z_base),
        corners_mm,
    })
}

#[allow(clippy::too_many_arguments)]
fn emit_bare_stud_framing_for_segment(
    seg: &WallSegmentIR,
    cuts: &[(f32, f32, f32, f32)],
    p0: Vec2,
    d: Vec2,
    n: Vec2,
    len: f32,
    y_min: f32,
    y_max: f32,
    z_base: f32,
    framing_mb: &mut MeshBuilder,
) {
    let plate_t = 0.0381f32;
    let stud_w = 0.0381f32;
    let header_h = 0.14f32;
    let h0 = (seg.height_start_m as f32).max(0.05);
    let h1 = (seg.height_end_m as f32).max(0.05);
    let wall_h_at = |u: f32| -> f32 {
        let f = (u / len).clamp(0.0, 1.0);
        (h0 + (h1 - h0) * f).max(0.05)
    };
    let y_center = 0.5 * (y_min + y_max);
    let stud_d = (y_max - y_min).max(0.02);
    let rot_z = d.y.atan2(d.x);
    let pt_at = |u: f32, y: f32, z: f32| -> Vec3 {
        let xy = p0 + d * u + n * y;
        Vec3::new(xy.x, xy.y, z_base + z)
    };

    // 1. Bottom plate (interrupted at door openings).
    for (s0, s1) in free_horizontal_spans(len, cuts, 0.0, plate_t + 0.01) {
        let span = s1 - s0;
        if span <= 0.02 {
            continue;
        }
        let center = p0 + d * (0.5 * (s0 + s1)) + n * y_center;
        framing_mb.push_oriented_box(
            Vec3::new(center.x, center.y, z_base + plate_t * 0.5),
            rot_z,
            Vec3::ZERO,
            Vec3::new(span, stud_d, plate_t),
        );
    }

    // 2. Double top plate following sloped/flat wall tops.
    let tp_thick = 2.0 * plate_t;
    let z0_hi = h0;
    let z1_hi = h1;
    let z0_lo = (h0 - tp_thick).max(plate_t);
    let z1_lo = (h1 - tp_thick).max(plate_t);
    if z0_hi - z0_lo > 0.005 || z1_hi - z1_lo > 0.005 {
        let l00 = pt_at(0.0, y_min, z0_lo);
        let l10 = pt_at(len, y_min, z1_lo);
        let l11 = pt_at(len, y_min, z1_hi);
        let l01 = pt_at(0.0, y_min, z0_hi);
        let r00 = pt_at(0.0, y_max, z0_lo);
        let r10 = pt_at(len, y_max, z1_lo);
        let r11 = pt_at(len, y_max, z1_hi);
        let r01 = pt_at(0.0, y_max, z0_hi);
        framing_mb.push_quad(l00, l10, l11, l01);
        framing_mb.push_quad(r10, r00, r01, r11);
        framing_mb.push_quad(l01, l11, r11, r01);
        framing_mb.push_quad(r00, r10, l10, l00);
        framing_mb.push_quad(r00, l00, l01, r01);
        framing_mb.push_quad(l10, r10, r11, l11);
    }

    // 3. Opening headers and window sill plates.
    for &(cx0, cx1, cz0, cz1) in cuts {
        let span = cx1 - cx0;
        if span <= 0.02 {
            continue;
        }
        let u_mid = 0.5 * (cx0 + cx1);
        let top_limit = (wall_h_at(u_mid) - tp_thick).max(plate_t + 0.02);
        let hdr_top = (cz1 + header_h).min(top_limit);
        if hdr_top - cz1 > 0.02 {
            let center = p0 + d * u_mid + n * y_center;
            framing_mb.push_oriented_box(
                Vec3::new(center.x, center.y, z_base + 0.5 * (cz1 + hdr_top)),
                rot_z,
                Vec3::ZERO,
                Vec3::new(span, stud_d, hdr_top - cz1),
            );
        }
        if cz0 > plate_t + 0.02 {
            let sill_lo = (cz0 - plate_t).max(plate_t);
            if cz0 - sill_lo > 0.01 {
                let center = p0 + d * u_mid + n * y_center;
                framing_mb.push_oriented_box(
                    Vec3::new(center.x, center.y, z_base + 0.5 * (sill_lo + cz0)),
                    rot_z,
                    Vec3::ZERO,
                    Vec3::new(span, stud_d, cz0 - sill_lo),
                );
            }
        }
    }

    // 4. Vertical studs: end studs, OC studs at wall.stud_spacing, and king studs at openings.
    let spacing = (seg.stud_spacing_m as f32).clamp(0.10, 2.44);
    let mut stud_centers: Vec<f32> = Vec::new();
    if len <= stud_w * 1.2 {
        stud_centers.push(0.5 * len);
    } else {
        stud_centers.push(0.5 * stud_w);
        stud_centers.push(len - 0.5 * stud_w);
        let mut u = spacing;
        while u < len - stud_w {
            stud_centers.push(u);
            u += spacing;
        }
    }
    for &(cx0, cx1, _, _) in cuts {
        if cx0 - 0.5 * stud_w >= 0.5 * stud_w {
            stud_centers.push(cx0 - 0.5 * stud_w);
        }
        if cx1 + 0.5 * stud_w <= len - 0.5 * stud_w {
            stud_centers.push(cx1 + 0.5 * stud_w);
        }
    }
    stud_centers.sort_by(|a, b| a.total_cmp(b));
    stud_centers.dedup_by(|a, b| (*a - *b).abs() < stud_w * 0.9);

    for uc in stud_centers {
        let top_z = (wall_h_at(uc) - tp_thick).max(plate_t + 0.02);
        let su0 = uc - 0.5 * stud_w;
        let su1 = uc + 0.5 * stud_w;
        let mut v_cuts: Vec<(f32, f32)> = cuts
            .iter()
            .filter(|(cx0, cx1, _, _)| su1 > *cx0 + 0.005 && su0 < *cx1 - 0.005)
            .map(|(_, _, cz0, cz1)| (*cz0, *cz1))
            .collect();
        v_cuts.sort_by(|a, b| a.0.total_cmp(&b.0));

        let mut z_cur = plate_t;
        let mut segs: Vec<(f32, f32)> = Vec::new();
        for (cz0, cz1) in v_cuts {
            if cz0 > z_cur + 0.02 {
                segs.push((z_cur, cz0.min(top_z)));
            }
            z_cur = z_cur.max(cz1);
        }
        if top_z > z_cur + 0.02 {
            segs.push((z_cur, top_z));
        }

        let center = p0 + d * uc + n * y_center;
        for (sz0, sz1) in segs {
            let sh = sz1 - sz0;
            if sh > 0.02 {
                framing_mb.push_oriented_box(
                    Vec3::new(center.x, center.y, z_base + 0.5 * (sz0 + sz1)),
                    rot_z,
                    Vec3::ZERO,
                    Vec3::new(stud_w, stud_d, sh),
                );
            }
        }
    }
}

fn emit_wall_meshes(
    wall: &WallIR,
    z_base: f32,
    segment_owner: &HashMap<WallSegmentGeomKey<'_>, (&str, usize, usize)>,
    parts: &mut Vec<MeshPart>,
) {
    let mut left_mb = MeshBuilder::new();
    let mut right_mb = MeshBuilder::new();
    let mut left_tile_mb = MeshBuilder::new();
    let mut right_tile_mb = MeshBuilder::new();
    let mut reveal_mb = MeshBuilder::new();
    let mut top_mb = MeshBuilder::new();
    let mut trim_mb = MeshBuilder::new();
    let mut framing_mb = MeshBuilder::new();
    let mut backing_mb = MeshBuilder::new();
    let mut any_bare = false;

    for (seg_idx, seg) in wall.segments.iter().enumerate() {
        if let Some(key) = wall_segment_geom_key(&wall.level_id, z_base, seg) {
            if segment_owner.get(&key).map(|&(id, idx, _)| (id, idx))
                != Some((wall.id.as_str(), seg_idx))
            {
                continue;
            }
        }
        let left_bare = is_bare_studs_finish(&seg.left_finish);
        let right_bare = is_bare_studs_finish(&seg.right_finish);
        let seg_bare = left_bare || right_bare;
        if seg_bare {
            any_bare = true;
        }
        let p0 = Vec2::new(seg.start_m[0] as f32, seg.start_m[1] as f32);
        let p1 = Vec2::new(seg.end_m[0] as f32, seg.end_m[1] as f32);
        let delta = p1 - p0;
        let len = delta.length();
        if len <= 1e-4 {
            continue;
        }
        let d = delta / len;
        let n = Vec2::new(-d.y, d.x);
        let thick = seg.thickness_m.max(0.02) as f32;
        let half_t = thick * 0.5;
        let sheath_t = (thick * 0.16).clamp(0.012, 0.019);
        let h0 = seg.height_start_m as f32;
        let h1 = seg.height_end_m as f32;
        let miter = segment_miter_profile(seg, len);

        let pt_left = |u: f32, z: f32| -> Vec3 {
            let l_min = miter.s_l0.min(miter.s_l1);
            let l_max = miter.s_l0.max(miter.s_l1);
            let ul = if u <= 1e-4 {
                miter.s_l0
            } else if u >= len - 1e-4 {
                miter.s_l1
            } else {
                u.clamp(l_min, l_max)
            };
            let xy = p0 + d * ul - n * half_t;
            Vec3::new(xy.x, xy.y, z_base + z)
        };
        let pt_right = |u: f32, z: f32| -> Vec3 {
            let r_min = miter.s_r0.min(miter.s_r1);
            let r_max = miter.s_r0.max(miter.s_r1);
            let ur = if u <= 1e-4 {
                miter.s_r0
            } else if u >= len - 1e-4 {
                miter.s_r1
            } else {
                u.clamp(r_min, r_max)
            };
            let xy = p0 + d * ur + n * half_t;
            Vec3::new(xy.x, xy.y, z_base + z)
        };
        let pt_at_y = |u: f32, y_off: f32, z: f32| -> Vec3 {
            let xy = p0 + d * u + n * y_off;
            Vec3::new(xy.x, xy.y, z_base + z)
        };
        let wall_h_at = |u: f32| -> f32 {
            let f = (u / len).clamp(0.0, 1.0);
            (h0 + (h1 - h0) * f).max(0.05)
        };

        // Partition [0, len] along U at opening boundaries.
        let mut splits: Vec<f32> = vec![0.0, len];
        let mut valid_cuts: Vec<(f32, f32, f32, f32)> = Vec::new();
        for cut in &seg.opening_cuts {
            let x0 = (cut.x0_m as f32).clamp(0.0, len);
            let x1 = (cut.x1_m as f32).clamp(0.0, len);
            if x1 - x0 <= 1e-4 {
                continue;
            }
            let z0 = (cut.z0_m as f32).max(0.0);
            let z1 = (cut.z1_m as f32).min(wall_h_at(x0).min(wall_h_at(x1)) - 0.005);
            if z1 - z0 <= 0.05 {
                continue;
            }
            splits.push(x0);
            splits.push(x1);
            valid_cuts.push((x0, x1, z0, z1));
        }
        splits.sort_by(|a, b| a.total_cmp(b));
        splits.dedup_by(|a, b| (*a - *b).abs() <= 1e-4);

        for win in splits.windows(2) {
            let ua = win[0];
            let ub = win[1];
            if ub - ua <= 1e-4 {
                continue;
            }
            let u_mid = 0.5 * (ua + ub);
            let ha = wall_h_at(ua);
            let hb = wall_h_at(ub);

            let mut cut_intervals: Vec<(f32, f32)> = valid_cuts
                .iter()
                .filter(|(cx0, cx1, _, _)| u_mid > *cx0 && u_mid < *cx1)
                .map(|(_, _, cz0, cz1)| (*cz0, *cz1))
                .collect();
            cut_intervals.sort_by(|a, b| a.0.total_cmp(&b.0));

            // Merge overlapping cut vertical intervals
            let mut merged_cuts: Vec<(f32, f32)> = Vec::new();
            for (cz0, cz1) in cut_intervals {
                if let Some(last) = merged_cuts.last_mut() {
                    if cz0 <= last.1 + 1e-4 {
                        last.1 = last.1.max(cz1);
                        continue;
                    }
                }
                merged_cuts.push((cz0, cz1));
            }

            // Solid vertical bands from Z=0 to wall top
            let mut z_cursor = 0.0f32;
            let mut bands: Vec<(f32, f32, bool)> = Vec::new();
            for (cz0, cz1) in &merged_cuts {
                if *cz0 - z_cursor > 1e-4 {
                    bands.push((z_cursor, *cz0, false));
                }
                z_cursor = z_cursor.max(*cz1);
            }
            bands.push((z_cursor, 1.0, true)); // top band extends to sloped wall top

            for (bz0, bz1_const, is_top_band) in bands {
                let z_top_a = if is_top_band { ha } else { bz1_const };
                let z_top_b = if is_top_band { hb } else { bz1_const };
                if z_top_a - bz0 <= 1e-4 || z_top_b - bz0 <= 1e-4 {
                    continue;
                }

                // Left face (y = 0, outward normal -n): CCW looking from -n is (ua,z0)->(ub,z0)->(ub,z1)->(ua,z1)
                if !left_bare {
                    left_mb.push_quad(
                        pt_left(ua, bz0),
                        pt_left(ub, bz0),
                        pt_left(ub, z_top_b),
                        pt_left(ua, z_top_a),
                    );
                } else if !right_bare {
                    let y_back = half_t - sheath_t;
                    backing_mb.push_quad(
                        pt_at_y(ua, y_back, bz0),
                        pt_at_y(ub, y_back, bz0),
                        pt_at_y(ub, y_back, z_top_b),
                        pt_at_y(ua, y_back, z_top_a),
                    );
                }
                // Right face (y = thick, outward normal +n): opposite winding
                if !right_bare {
                    right_mb.push_quad(
                        pt_right(ub, bz0),
                        pt_right(ua, bz0),
                        pt_right(ua, z_top_a),
                        pt_right(ub, z_top_b),
                    );
                } else if !left_bare {
                    let y_back = -half_t + sheath_t;
                    backing_mb.push_quad(
                        pt_at_y(ub, y_back, bz0),
                        pt_at_y(ua, y_back, bz0),
                        pt_at_y(ua, y_back, z_top_a),
                        pt_at_y(ub, y_back, z_top_b),
                    );
                }

                // Top / reveal bottom horizontal cap
                if is_top_band {
                    if !seg_bare {
                        top_mb.push_quad(
                            pt_left(ua, z_top_a),
                            pt_left(ub, z_top_b),
                            pt_right(ub, z_top_b),
                            pt_right(ua, z_top_a),
                        );
                    }
                } else {
                    // Window sill reveal (top of solid band beneath a cut)
                    reveal_mb.push_quad(
                        pt_left(ua, z_top_a),
                        pt_left(ub, z_top_b),
                        pt_right(ub, z_top_b),
                        pt_right(ua, z_top_a),
                    );
                }

                // Bottom / header reveal
                if bz0 <= 1e-4 {
                    if !seg_bare {
                        top_mb.push_quad(
                            pt_right(ua, bz0),
                            pt_right(ub, bz0),
                            pt_left(ub, bz0),
                            pt_left(ua, bz0),
                        );
                    }
                } else {
                    reveal_mb.push_quad(
                        pt_right(ua, bz0),
                        pt_right(ub, bz0),
                        pt_left(ub, bz0),
                        pt_left(ua, bz0),
                    );
                }
            }
        }

        if seg_bare {
            let y_min = if left_bare {
                -half_t
            } else {
                -half_t + sheath_t
            };
            let y_max = if right_bare {
                half_t
            } else {
                half_t - sheath_t
            };
            emit_bare_stud_framing_for_segment(
                seg,
                &valid_cuts,
                p0,
                d,
                n,
                len,
                y_min,
                y_max,
                z_base,
                &mut framing_mb,
            );
        }

        // Start cap (u = 0) & End cap (u = len)
        if !seg_bare {
            top_mb.push_quad(
                pt_right(0.0, 0.0),
                pt_left(0.0, 0.0),
                pt_left(0.0, h0.max(0.05)),
                pt_right(0.0, h0.max(0.05)),
            );
            top_mb.push_quad(
                pt_left(len, 0.0),
                pt_right(len, 0.0),
                pt_right(len, h1.max(0.05)),
                pt_left(len, h1.max(0.05)),
            );
        }

        // Vertical reveal jambs for each opening cut
        for &(x0, x1, z0, z1) in &valid_cuts {
            if x0 > 1e-4 {
                reveal_mb.push_quad(
                    pt_left(x0, z0),
                    pt_right(x0, z0),
                    pt_right(x0, z1),
                    pt_left(x0, z1),
                );
            }
            if x1 < len - 1e-4 {
                reveal_mb.push_quad(
                    pt_right(x1, z0),
                    pt_left(x1, z0),
                    pt_left(x1, z1),
                    pt_right(x1, z1),
                );
            }
        }

        // Continuous baseboards, crown molding, and chair rails skipping intersecting cuts.
        emit_wall_moldings_for_segment(
            seg,
            &valid_cuts,
            &BaseboardFrame {
                p0,
                d,
                n,
                thick,
                z_base,
            },
            &mut trim_mb,
        );
        // Optional proud backsplash / wainscot tile zones clipped around opening cuts.
        emit_wall_tile_bands_for_segment(
            seg,
            &valid_cuts,
            &BaseboardFrame {
                p0,
                d,
                n,
                thick,
                z_base,
            },
            &mut left_tile_mb,
            &mut right_tile_mb,
        );
    }

    let first_seg = wall.segments.first();
    let left_mat = first_seg
        .map(|s| {
            let pat = s.left_tile_pattern.trim().to_lowercase();
            let zone = s.left_tile_zone.trim().to_lowercase();
            if pat != "none" && !pat.is_empty() && zone == "full" {
                wall_tile_material(&pat, s.left_tile_scale, s.left_tile_color.or(s.left_color))
            } else {
                wall_finish_material(&s.left_finish, s.left_color)
            }
        })
        .unwrap_or_else(|| wall_finish_material("Drywall", None));
    let right_mat = first_seg
        .map(|s| {
            let pat = s.right_tile_pattern.trim().to_lowercase();
            let zone = s.right_tile_zone.trim().to_lowercase();
            if pat != "none" && !pat.is_empty() && zone == "full" {
                wall_tile_material(
                    &pat,
                    s.right_tile_scale,
                    s.right_tile_color.or(s.right_color),
                )
            } else {
                wall_finish_material(&s.right_finish, s.right_color)
            }
        })
        .unwrap_or_else(|| wall_finish_material("Drywall", None));
    let trim_color = first_seg.and_then(|s| s.trim_color);

    if let Some(p) = left_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "LeftFace",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        left_mat.clone(),
    ) {
        parts.push(p);
    }
    if let Some(p) = right_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "RightFace",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        right_mat,
    ) {
        parts.push(p);
    }
    let edge_mat = if any_bare {
        framing_lumber_material()
    } else {
        left_mat
    };
    let top_mat = if any_bare {
        framing_lumber_material()
    } else {
        wall_finish_material("Drywall", None)
    };
    if let Some(p) = reveal_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "Reveal",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        edge_mat,
    ) {
        parts.push(p);
    }
    if let Some(p) = top_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "TopEdge",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        top_mat,
    ) {
        parts.push(p);
    }
    if let Some(p) = framing_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "BareFraming",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        framing_lumber_material(),
    ) {
        parts.push(p);
    }
    if let Some(p) = backing_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "BareBacking",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        exposed_wall_backing_material(),
    ) {
        parts.push(p);
    }
    if let Some(p) = trim_mb.into_part(
        &wall.id,
        "wall",
        &wall.level_id,
        "Baseboard",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: false,
        },
        trim_material_with_color(trim_color),
    ) {
        parts.push(p);
    }
    if let Some(seg0) = first_seg {
        if let Some(p) = left_tile_mb.into_part(
            &wall.id,
            "wall",
            &wall.level_id,
            "LeftBacksplash",
            PartFlags {
                is_roof_or_ceiling: false,
                is_wall: false,
            },
            wall_tile_material(
                &seg0.left_tile_pattern,
                seg0.left_tile_scale,
                seg0.left_tile_color.or(seg0.left_color),
            ),
        ) {
            parts.push(p);
        }
        if let Some(p) = right_tile_mb.into_part(
            &wall.id,
            "wall",
            &wall.level_id,
            "RightBacksplash",
            PartFlags {
                is_roof_or_ceiling: false,
                is_wall: false,
            },
            wall_tile_material(
                &seg0.right_tile_pattern,
                seg0.right_tile_scale,
                seg0.right_tile_color.or(seg0.right_color),
            ),
        ) {
            parts.push(p);
        }
    }
}

struct BaseboardFrame {
    p0: Vec2,
    d: Vec2,
    n: Vec2,
    thick: f32,
    z_base: f32,
}

fn free_horizontal_spans(
    len: f32,
    cuts: &[(f32, f32, f32, f32)],
    band_z0: f32,
    band_z1: f32,
) -> Vec<(f32, f32)> {
    let mut blocked: Vec<(f32, f32)> = cuts
        .iter()
        .filter(|(_, _, z0, z1)| *z0 < band_z1 && *z1 > band_z0)
        .map(|(x0, x1, _, _)| (*x0, *x1))
        .collect();
    blocked.sort_by(|a, b| a.0.total_cmp(&b.0));

    let mut spans: Vec<(f32, f32)> = Vec::new();
    let mut cursor = 0.0f32;
    for (a, b) in blocked {
        if a - cursor > 0.03 {
            spans.push((cursor, a));
        }
        cursor = cursor.max(b);
    }
    if len - cursor > 0.03 {
        spans.push((cursor, len));
    }
    spans
}

fn emit_wall_moldings_for_segment(
    seg: &WallSegmentIR,
    cuts: &[(f32, f32, f32, f32)],
    frame: &BaseboardFrame,
    trim_mb: &mut MeshBuilder,
) {
    let BaseboardFrame {
        p0,
        d,
        n,
        thick,
        z_base,
    } = *frame;
    let left_bare = is_bare_studs_finish(&seg.left_finish);
    let right_bare = is_bare_studs_finish(&seg.right_finish);
    let left_bb = seg.left_baseboard && !left_bare;
    let right_bb = seg.right_baseboard && !right_bare;
    let has_base = left_bb || right_bb;
    let left_crown = if left_bare {
        "none".to_string()
    } else {
        seg.left_crown.trim().to_lowercase()
    };
    let right_crown = if right_bare {
        "none".to_string()
    } else {
        seg.right_crown.trim().to_lowercase()
    };
    let left_chair = if left_bare {
        "none".to_string()
    } else {
        seg.left_chair_rail.trim().to_lowercase()
    };
    let right_chair = if right_bare {
        "none".to_string()
    } else {
        seg.right_chair_rail.trim().to_lowercase()
    };
    let has_crown = (left_crown != "none" && !left_crown.is_empty())
        || (right_crown != "none" && !right_crown.is_empty());
    let has_chair = (left_chair != "none" && !left_chair.is_empty())
        || (right_chair != "none" && !right_chair.is_empty());
    if !has_base && !has_crown && !has_chair {
        return;
    }

    let len = p0.distance(Vec2::new(seg.end_m[0] as f32, seg.end_m[1] as f32));
    if len <= 0.04 {
        return;
    }
    let rot_z = d.y.atan2(d.x);
    let half_t = thick * 0.5;
    let miter = segment_miter_profile(seg, len);

    // 1. Baseboards with selectable architectural profile.
    if has_base {
        let bb_profile = seg.baseboard_profile.trim().to_lowercase();
        let (bb_h, bb_t, bevel_h, extra_tier) = match bb_profile.as_str() {
            "craftsman" => (0.140f32, 0.019f32, 0.020f32, true),
            "modern" => (0.089f32, 0.014f32, 0.0f32, false),
            "victorian" => (0.178f32, 0.022f32, 0.028f32, true),
            _ => (0.115f32, 0.018f32, 0.018f32, false),
        };
        let max_m = 4.0 * bb_t;
        let shift_l = ((seg.left_angle_rad as f32).tan() * bb_t).clamp(-max_m, max_m);
        let shift_r = ((seg.right_angle_rad as f32).tan() * bb_t).clamp(-max_m, max_m);
        for (s0, s1) in free_horizontal_spans(len, cuts, 0.0, 0.10) {
            for (enabled, is_left) in [(left_bb, true), (right_bb, false)] {
                if !enabled {
                    continue;
                }
                let (m0, m1) = if is_left {
                    (
                        if s0 <= 1e-3 { miter.s_l0 - shift_l } else { s0 },
                        if s1 >= len - 1e-3 {
                            miter.s_l1 - shift_r
                        } else {
                            s1
                        },
                    )
                } else {
                    (
                        if s0 <= 1e-3 { miter.s_r0 + shift_l } else { s0 },
                        if s1 >= len - 1e-3 {
                            miter.s_r1 + shift_r
                        } else {
                            s1
                        },
                    )
                };
                let span_len = m1 - m0;
                if span_len <= 0.01 {
                    continue;
                }
                let uc = 0.5 * (m0 + m1);
                let sign = if is_left { -1.0f32 } else { 1.0f32 };
                let center = p0 + d * uc + n * (sign * (half_t + bb_t * 0.5));
                let body_h = (bb_h - bevel_h).max(0.02);
                trim_mb.push_oriented_box(
                    Vec3::new(center.x, center.y, z_base + body_h * 0.5),
                    rot_z,
                    Vec3::ZERO,
                    Vec3::new(span_len, bb_t, body_h),
                );
                if bevel_h > 0.001 {
                    trim_mb.push_oriented_box(
                        Vec3::new(center.x, center.y, z_base + bb_h - bevel_h * 0.5),
                        rot_z,
                        Vec3::new(0.0, -sign * bb_t * 0.18, 0.0),
                        Vec3::new(span_len, bb_t * 0.64, bevel_h),
                    );
                }
                if extra_tier {
                    let cap_h = 0.016f32;
                    trim_mb.push_oriented_box(
                        Vec3::new(center.x, center.y, z_base + bb_h + cap_h * 0.5),
                        rot_z,
                        Vec3::new(0.0, -sign * bb_t * 0.25, 0.0),
                        Vec3::new(span_len, bb_t * 0.50, cap_h),
                    );
                }
            }
        }
    }

    // 2. Crown molding along top of wall.
    let wall_top = z_base + (seg.height_start_m as f32).min(seg.height_end_m as f32);
    for (profile, is_left) in [(left_crown.as_str(), true), (right_crown.as_str(), false)] {
        if profile == "none" || profile.is_empty() {
            continue;
        }
        let (cr_h, cr_proj, stepped) = match profile {
            "cove" => (0.089f32, 0.064f32, false),
            "colonial" => (0.114f32, 0.089f32, true),
            "craftsman" => (0.102f32, 0.056f32, true),
            "modern" => (0.064f32, 0.032f32, false),
            _ => (0.089f32, 0.064f32, false),
        };
        let sign = if is_left { -1.0f32 } else { 1.0f32 };
        let uc = 0.5 * len;
        // Upper crown frieze seated flush against ceiling edge.
        let top_h = cr_h * if stepped { 0.45 } else { 1.0 };
        let center_top = p0 + d * uc + n * (sign * (half_t + cr_proj * 0.5));
        trim_mb.push_oriented_box(
            Vec3::new(center_top.x, center_top.y, wall_top - top_h * 0.5),
            rot_z,
            Vec3::ZERO,
            Vec3::new(len, cr_proj, top_h),
        );
        if stepped {
            let low_h = cr_h - top_h;
            let low_p = cr_proj * 0.58;
            let center_low = p0 + d * uc + n * (sign * (half_t + low_p * 0.5));
            trim_mb.push_oriented_box(
                Vec3::new(center_low.x, center_low.y, wall_top - top_h - low_h * 0.5),
                rot_z,
                Vec3::ZERO,
                Vec3::new(len, low_p, low_h),
            );
        }
    }

    // 3. Chair rail skipping intersecting doors and windows.
    for (profile, is_left) in [(left_chair.as_str(), true), (right_chair.as_str(), false)] {
        if profile == "none" || profile.is_empty() {
            continue;
        }
        let (rail_z_rel, rail_h, rail_t) = match profile {
            "craftsman" => (0.9144f32, 0.076f32, 0.022f32),
            "wainscot_cap" => (1.0668f32, 0.064f32, 0.028f32),
            _ => (0.9144f32, 0.064f32, 0.020f32),
        };
        let sign = if is_left { -1.0f32 } else { 1.0f32 };
        let band_z0 = rail_z_rel - rail_h * 0.5;
        let band_z1 = rail_z_rel + rail_h * 0.5;
        for (s0, s1) in free_horizontal_spans(len, cuts, band_z0, band_z1) {
            let span_len = s1 - s0;
            if span_len <= 0.01 {
                continue;
            }
            let uc = 0.5 * (s0 + s1);
            let center = p0 + d * uc + n * (sign * (half_t + rail_t * 0.5));
            trim_mb.push_oriented_box(
                Vec3::new(center.x, center.y, z_base + rail_z_rel),
                rot_z,
                Vec3::ZERO,
                Vec3::new(span_len, rail_t, rail_h),
            );
        }
    }
}

fn emit_wall_tile_bands_for_segment(
    seg: &WallSegmentIR,
    cuts: &[(f32, f32, f32, f32)],
    frame: &BaseboardFrame,
    left_tile_mb: &mut MeshBuilder,
    right_tile_mb: &mut MeshBuilder,
) {
    let BaseboardFrame {
        p0,
        d,
        n,
        thick,
        z_base,
    } = *frame;
    let len = p0.distance(Vec2::new(seg.end_m[0] as f32, seg.end_m[1] as f32));
    if len <= 0.04 {
        return;
    }
    let wall_h = (seg.height_start_m as f32).min(seg.height_end_m as f32);
    let half_t = thick * 0.5;
    let proud = 0.004f32;
    let rot_z = d.y.atan2(d.x);

    for (pattern, zone, is_left) in [
        (&seg.left_tile_pattern, &seg.left_tile_zone, true),
        (&seg.right_tile_pattern, &seg.right_tile_zone, false),
    ] {
        let pat = pattern.trim().to_lowercase();
        let zname = zone.trim().to_lowercase();
        if pat.is_empty() || pat == "none" || zname == "full" {
            continue;
        }
        let (band_z0, band_z1) = match zname.as_str() {
            "backsplash" => (0.9144f32, 1.3716f32.min(wall_h)),
            "wainscot" => (0.0f32, 1.0668f32.min(wall_h)),
            _ => continue,
        };
        if band_z1 - band_z0 <= 0.02 {
            continue;
        }
        let target_mb = if is_left {
            &mut *left_tile_mb
        } else {
            &mut *right_tile_mb
        };
        let sign = if is_left { -1.0f32 } else { 1.0f32 };
        for (s0, s1) in free_horizontal_spans(len, cuts, band_z0, band_z1) {
            let span_len = s1 - s0;
            if span_len <= 0.01 {
                continue;
            }
            let uc = 0.5 * (s0 + s1);
            let center = p0 + d * uc + n * (sign * (half_t + proud * 0.5));
            target_mb.push_oriented_box(
                Vec3::new(center.x, center.y, z_base + 0.5 * (band_z0 + band_z1)),
                rot_z,
                Vec3::ZERO,
                Vec3::new(span_len, proud, band_z1 - band_z0),
            );
        }
    }
}

fn emit_room_meshes(room: &RoomIR, parts: &mut Vec<MeshPart>) {
    if room.outer_m.len() < 3 {
        return;
    }
    let mut floor_mb = MeshBuilder::new();
    let mut soffit_mb = MeshBuilder::new();
    let z_top = room.z_top_m as f32;
    let thick = (room.thickness_m as f32).max(0.02);
    let raw_bot = z_top - thick;
    let floor_poly: &[[f64; 2]] = if room.floor_outer_m.len() >= 3 {
        &room.floor_outer_m
    } else {
        &room.outer_m
    };
    let is_upper_floor = raw_bot > 0.05;
    if is_upper_floor {
        // Tuck upper-floor undersides 2mm above ceiling plane to prevent Z-fighting
        // and paint exposed soffits with ceiling material rather than upper floor textures.
        let z_bot = (raw_bot + 0.002).min(z_top - 0.005);
        floor_mb.push_extruded_polygon_with_bottom(
            Some(&mut soffit_mb),
            floor_poly,
            &room.floor_holes_m,
            z_bot,
            z_top,
        );
    } else {
        floor_mb.push_extruded_polygon(floor_poly, &room.floor_holes_m, raw_bot, z_top);
    }
    if let Some(p) = floor_mb.into_part(
        &room.id,
        "room",
        &room.level_id,
        "Floor",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: false,
        },
        floor_material(
            &room.floor_pattern,
            room.pattern_rotation_deg,
            room.pattern_scale,
        ),
    ) {
        parts.push(p);
    }
    if is_upper_floor {
        if let Some(p) = soffit_mb.into_part(
            &room.id,
            "room",
            &room.level_id,
            "FloorSoffit",
            PartFlags {
                is_roof_or_ceiling: false,
                is_wall: false,
            },
            ceiling_material(),
        ) {
            parts.push(p);
        }
    }

    if !room.guardrail_paths_m.is_empty() {
        let mut guard_mb = MeshBuilder::new();
        let guard_h = (room.guardrail_height_m as f32).clamp(0.5, 2.0);
        emit_railing_paths(&mut guard_mb, &room.guardrail_paths_m, guard_h);
        if let Some(p) = guard_mb.into_part(
            &room.id,
            "room",
            &room.level_id,
            "Guardrail",
            PartFlags {
                is_roof_or_ceiling: false,
                is_wall: false,
            },
            railing_material(),
        ) {
            parts.push(p);
        }
    }

    let z_ceil = room.ceiling_z_m as f32;
    let ceil_mat = ceiling_material_for_pattern(
        &room.ceiling_pattern,
        room.ceiling_pattern_rotation_deg,
        room.ceiling_pattern_scale,
        room.ceiling_color,
    );
    if !room.ceiling_facets_m.is_empty() {
        let mut ceil_mb = MeshBuilder::new();
        for facet in &room.ceiling_facets_m {
            if facet.len() < 3 {
                continue;
            }
            let pts: Vec<Vec3> = facet
                .iter()
                .map(|p| Vec3::new(p[0] as f32, p[1] as f32, p[2] as f32))
                .collect();
            let mut clean: Vec<Vec3> = Vec::with_capacity(pts.len());
            for pt in pts {
                if clean.last().is_none_or(|prev| prev.distance(pt) > 1e-4) {
                    clean.push(pt);
                }
            }
            if clean.len() >= 2 && clean[0].distance(clean[clean.len() - 1]) <= 1e-4 {
                clean.pop();
            }
            if clean.len() < 3 {
                continue;
            }

            let mut avg_n = Vec3::ZERO;
            let centroid = clean.iter().copied().sum::<Vec3>() / (clean.len() as f32);
            for i in 0..clean.len() {
                let a = clean[i] - centroid;
                let b = clean[(i + 1) % clean.len()] - centroid;
                avg_n += a.cross(b);
            }
            if avg_n.z < 0.0 {
                clean.reverse();
            }

            let is_flat_at_ceil =
                z_ceil > z_top + 0.1 && clean.iter().all(|p| (p.z - z_ceil).abs() <= 0.002);
            let (top, bot): (Vec<Vec3>, Vec<Vec3>) = if is_flat_at_ceil {
                (
                    clean
                        .iter()
                        .map(|p| Vec3::new(p.x, p.y, p.z + 0.04))
                        .collect(),
                    clean.iter().map(|p| Vec3::new(p.x, p.y, p.z)).collect(),
                )
            } else {
                // Tuck pitched/roof-clipped ceiling cleanly below the roof soffit to avoid Z-fighting.
                (
                    clean
                        .iter()
                        .map(|p| Vec3::new(p.x, p.y, p.z - 0.005))
                        .collect(),
                    clean
                        .iter()
                        .map(|p| Vec3::new(p.x, p.y, p.z - 0.045))
                        .collect(),
                )
            };

            let xy_pts: Vec<[f64; 2]> = clean.iter().map(|p| [p.x as f64, p.y as f64]).collect();
            let coords: Vec<f64> = xy_pts.iter().flat_map(|p| [p[0], p[1]]).collect();
            let tris = earcutr::earcut(&coords, &[], 2).unwrap_or_default();
            if !tris.is_empty() {
                for &[i0, i1, i2] in tris.as_chunks::<3>().0 {
                    let ta = top[i0];
                    let tb = top[i1];
                    let tc = top[i2];
                    ceil_mb.push_tri(ta, tb, tc, [[ta.x, ta.y], [tb.x, tb.y], [tc.x, tc.y]]);
                    let ba = bot[i0];
                    let bb = bot[i1];
                    let bc = bot[i2];
                    ceil_mb.push_tri(ba, bc, bb, [[ba.x, ba.y], [bc.x, bc.y], [bb.x, bb.y]]);
                }
            } else {
                for i in 1..(clean.len() - 1) {
                    let ta = top[0];
                    let tb = top[i];
                    let tc = top[i + 1];
                    ceil_mb.push_tri(ta, tb, tc, [[ta.x, ta.y], [tb.x, tb.y], [tc.x, tc.y]]);
                    let ba = bot[0];
                    let bb = bot[i];
                    let bc = bot[i + 1];
                    ceil_mb.push_tri(ba, bc, bb, [[ba.x, ba.y], [bc.x, bc.y], [bb.x, bb.y]]);
                }
            }

            for i in 0..clean.len() {
                let j = (i + 1) % clean.len();
                ceil_mb.push_quad(bot[i], bot[j], top[j], top[i]);
            }
        }
        for wall_poly in &room.ceiling_gable_walls_m {
            if wall_poly.len() < 3 {
                continue;
            }
            let wpts: Vec<Vec3> = wall_poly
                .iter()
                .map(|p| Vec3::new(p[0] as f32, p[1] as f32, p[2] as f32))
                .collect();
            for i in 1..(wpts.len() - 1) {
                let a = wpts[0];
                let b = wpts[i];
                let c = wpts[i + 1];
                let uva = [a.x + a.y, a.z];
                let uvb = [b.x + b.y, b.z];
                let uvc = [c.x + c.y, c.z];
                ceil_mb.push_tri(a, b, c, [uva, uvb, uvc]);
                ceil_mb.push_tri(a, c, b, [uva, uvc, uvb]);
            }
        }
        if let Some(p) = ceil_mb.into_part(
            &room.id,
            "room",
            &room.level_id,
            "Ceiling",
            PartFlags {
                is_roof_or_ceiling: true,
                is_wall: false,
            },
            ceil_mat.clone(),
        ) {
            parts.push(p);
        }
        return;
    }

    if z_ceil > z_top + 0.1 {
        let mut ceil_mb = MeshBuilder::new();
        let z_slab_top = (room.ceiling_slab_top_m as f32).max(z_ceil);
        let ceil_cap_top = z_slab_top + 0.05;
        if room.ceiling_tray_inner_m.len() >= 3 && z_slab_top > z_ceil + 0.02 {
            let mut ring_holes = room.ceiling_holes_m.clone();
            ring_holes.push(room.ceiling_tray_inner_m.clone());
            ceil_mb.push_extruded_polygon(&room.outer_m, &ring_holes, z_ceil, ceil_cap_top);
            ceil_mb.push_extruded_polygon(
                &room.ceiling_tray_inner_m,
                &room.ceiling_holes_m,
                z_slab_top,
                ceil_cap_top,
            );
        } else {
            ceil_mb.push_extruded_polygon(
                &room.outer_m,
                &room.ceiling_holes_m,
                z_ceil,
                ceil_cap_top,
            );
        }
        if let Some(p) = ceil_mb.into_part(
            &room.id,
            "room",
            &room.level_id,
            "Ceiling",
            PartFlags {
                is_roof_or_ceiling: true,
                is_wall: false,
            },
            ceil_mat,
        ) {
            parts.push(p);
        }
    }
}

fn quant_opt_color(c: Option<[f64; 3]>) -> Option<[u16; 3]> {
    c.map(|rgb| {
        [
            (rgb[0].clamp(0.0, 1.0) * 1000.0).round() as u16,
            (rgb[1].clamp(0.0, 1.0) * 1000.0).round() as u16,
            (rgb[2].clamp(0.0, 1.0) * 1000.0).round() as u16,
        ]
    })
}

/// Compute a right-handed, slope-aligned UV basis `(u_axis, v_axis, origin)` in **meters**
/// for a roof facet whose vertices `pts` (Z-up) have upward-facing normal `normal`.
///
/// `u_axis` runs horizontally along the eave (`u_axis.z == 0`), `v_axis` runs straight
/// down-slope (perpendicular to the eave, matching top-to-bottom texture row order so
/// `v = 0` sits toward the ridge), `u_axis.cross(v_axis)` aligns with `+normal` (keeping
/// tangent frames right-handed in GL cotangent and RT BVH normal mapping), and `origin`
/// is anchored at the facet's lowest-Z vertex so courses align cleanly across eaves and
/// matching hip/valley facets.
fn roof_facet_uv_basis(pts: &[Vec3], normal: Vec3) -> (Vec3, Vec3, Vec3) {
    let n = normal.normalize_or_zero();
    let origin = pts
        .iter()
        .copied()
        .min_by(|a, b| a.z.total_cmp(&b.z))
        .unwrap_or(Vec3::ZERO);
    let up_raw = Vec3::Z - n * n.z;
    if up_raw.length_squared() > 1e-8 {
        let up_slope = up_raw.normalize();
        let u_axis = n.cross(up_slope).normalize_or_zero();
        let v_axis = -up_slope;
        return (u_axis, v_axis, origin);
    }

    // Flat-facet fallback: align U along the longest horizontal edge and V perpendicular in XY.
    let mut best_edge = Vec3::X;
    let mut best_len2 = 0.0f32;
    for i in 0..pts.len() {
        let a = pts[i];
        let b = pts[(i + 1) % pts.len()];
        let d = Vec3::new(b.x - a.x, b.y - a.y, 0.0);
        let len2 = d.length_squared();
        if len2 > best_len2 {
            best_len2 = len2;
            best_edge = d;
        }
    }
    let u_axis = if best_len2 > 1e-8 {
        best_edge.normalize()
    } else {
        Vec3::X
    };
    let v_raw = Vec3::Z.cross(u_axis);
    let v_axis = if v_raw.length_squared() > 1e-8 {
        v_raw.normalize()
    } else {
        Vec3::Y
    };
    (u_axis, v_axis, origin)
}

fn emit_roof_meshes(roof: &RoofIR, ext_finish: &str, parts: &mut Vec<MeshPart>) {
    let mut roof_mb = MeshBuilder::new();
    let thick = (roof.thickness_m as f32).max(0.04);

    for facet in &roof.facets {
        if facet.vertices_m.len() < 3 {
            continue;
        }
        let top_pts: Vec<Vec3> = facet
            .vertices_m
            .iter()
            .map(|p| Vec3::new(p[0] as f32, p[1] as f32, p[2] as f32))
            .collect();
        // Deduplicate very close consecutive points
        let mut clean: Vec<Vec3> = Vec::with_capacity(top_pts.len());
        for pt in top_pts {
            if clean.last().is_none_or(|prev| prev.distance(pt) > 1e-4) {
                clean.push(pt);
            }
        }
        if clean.len() >= 2 && clean[0].distance(*clean.last().unwrap_or(&clean[0])) <= 1e-4 {
            clean.pop();
        }
        if clean.len() < 3 {
            continue;
        }

        // Compute average polygon normal to orient top face upward (+Z)
        let mut avg_n = Vec3::ZERO;
        let centroid = clean.iter().copied().sum::<Vec3>() / (clean.len() as f32);
        for i in 0..clean.len() {
            let a = clean[i] - centroid;
            let b = clean[(i + 1) % clean.len()] - centroid;
            avg_n += a.cross(b);
        }
        if avg_n.z < 0.0 {
            clean.reverse();
            avg_n = -avg_n;
        }
        // `clean` sits on the bearing plate / soffit plane; extrude roof deck upward matching HB5.
        let top: Vec<Vec3> = clean
            .iter()
            .map(|p| Vec3::new(p.x, p.y, p.z + thick))
            .collect();

        let (u_axis, v_axis, top_origin) = roof_facet_uv_basis(&top, avg_n);
        let (bot_u, bot_v, bot_origin) = roof_facet_uv_basis(&clean, avg_n);
        let top_uv = |p: Vec3| -> [f32; 2] {
            let d = p - top_origin;
            [d.dot(u_axis), d.dot(v_axis)]
        };
        let bot_uv = |p: Vec3| -> [f32; 2] {
            let d = p - bot_origin;
            [d.dot(bot_u), d.dot(bot_v)]
        };

        // Project onto horizontal plane for clean earcutr triangulation of polygon facet
        let xy_pts: Vec<[f64; 2]> = clean.iter().map(|p| [p.x as f64, p.y as f64]).collect();
        let coords: Vec<f64> = xy_pts.iter().flat_map(|p| [p[0], p[1]]).collect();
        let tris = earcutr::earcut(&coords, &[], 2).unwrap_or_default();
        if !tris.is_empty() {
            for &[i0, i1, i2] in tris.as_chunks::<3>().0 {
                let ta = top[i0];
                let tb = top[i1];
                let tc = top[i2];
                roof_mb.push_tri(ta, tb, tc, [top_uv(ta), top_uv(tb), top_uv(tc)]);
                let ba = clean[i0];
                let bb = clean[i1];
                let bc = clean[i2];
                roof_mb.push_tri(ba, bc, bb, [bot_uv(ba), bot_uv(bc), bot_uv(bb)]);
            }
        } else {
            for i in 1..(clean.len() - 1) {
                let ta = top[0];
                let tb = top[i];
                let tc = top[i + 1];
                roof_mb.push_tri(ta, tb, tc, [top_uv(ta), top_uv(tb), top_uv(tc)]);
                let ba = clean[0];
                let bb = clean[i];
                let bc = clean[i + 1];
                roof_mb.push_tri(ba, bc, bb, [bot_uv(ba), bot_uv(bc), bot_uv(bb)]);
            }
        }

        // Fascia perimeter quads
        for i in 0..clean.len() {
            let j = (i + 1) % clean.len();
            roof_mb.push_quad(clean[i], clean[j], top[j], top[i]);
        }
    }

    if let Some(p) = roof_mb.into_part(
        &roof.id,
        "roof",
        &roof.level_id,
        "RoofDeck",
        PartFlags {
            is_roof_or_ceiling: true,
            is_wall: false,
        },
        roof_material(&roof.material),
    ) {
        parts.push(p);
    }

    // Gable wall infills (stay visible when roofs are hidden since they belong to exterior walls)
    type GableBucketKey = (String, String, Option<[u16; 3]>);
    let mut gables_by_mat: BTreeMap<GableBucketKey, (MeshBuilder, Option<[f64; 3]>)> =
        BTreeMap::new();
    for g in &roof.gable_infills {
        let a = Vec2::new(g.p_start_m[0] as f32, g.p_start_m[1] as f32);
        let b = Vec2::new(g.p_end_m[0] as f32, g.p_end_m[1] as f32);
        let pk = Vec2::new(g.p_peak_m[0] as f32, g.p_peak_m[1] as f32);
        let dir = b - a;
        let len = dir.length();
        if len <= 1e-4 {
            continue;
        }
        let u = dir / len;
        let n = Vec2::new(-u.y, u.x);
        let t = (g.thickness_m as f32).max(0.02);
        let half_t = t * 0.5;
        let zb0 = g.z_base_m as f32;
        let zb1 = g.z_end_m.unwrap_or(g.z_base_m) as f32;
        let zp = g.z_peak_m as f32;

        let l0 = Vec3::new(a.x - n.x * half_t, a.y - n.y * half_t, zb0);
        let mut l1 = Vec3::new(b.x - n.x * half_t, b.y - n.y * half_t, zb1);
        let mut lp = Vec3::new(pk.x - n.x * half_t, pk.y - n.y * half_t, zp);
        let cross = (l1 - l0).cross(lp - l0);
        if cross.length_squared() <= 1e-8 {
            continue;
        }

        let lvl_id = if g.level_id.is_empty() {
            roof.level_id.clone()
        } else {
            g.level_id.clone()
        };
        let ext_fin = if g.finish.is_empty() {
            ext_finish
        } else {
            &g.finish
        };
        let ext_col = g.color;

        let l_fin = if g.left_finish.is_empty() {
            ext_fin
        } else {
            &g.left_finish
        };
        let l_col = if g.left_finish.is_empty() && g.left_color.is_none() {
            ext_col
        } else {
            g.left_color
        };

        let r_fin = if g.right_finish.is_empty() {
            ext_fin
        } else {
            &g.right_finish
        };
        let r_col = if g.right_finish.is_empty() && g.right_color.is_none() {
            ext_col
        } else {
            g.right_color
        };

        let r0 = Vec3::new(a.x + n.x * half_t, a.y + n.y * half_t, zb0);
        let mut r1 = Vec3::new(b.x + n.x * half_t, b.y + n.y * half_t, zb1);
        let mut rp = Vec3::new(pk.x + n.x * half_t, pk.y + n.y * half_t, zp);

        let pk_u = (pk - a).dot(u);
        // Align V with world Z (meters) so horizontal siding courses match across
        // split trapezoid triangles, sloped-bottom cheek triangles, and adjacent walls.
        let uv0 = [0.0, zb0];
        let mut uv1 = [len, zb1];
        let mut uvp = [pk_u, zp];

        let n3 = Vec3::new(n.x, n.y, 0.0);
        if cross.dot(n3) > 0.0 {
            std::mem::swap(&mut l1, &mut lp);
            std::mem::swap(&mut r1, &mut rp);
            std::mem::swap(&mut uv1, &mut uvp);
        }

        let left_entry = gables_by_mat
            .entry((lvl_id.clone(), l_fin.to_string(), quant_opt_color(l_col)))
            .or_insert_with(|| (MeshBuilder::new(), l_col));
        left_entry.0.push_tri(l0, l1, lp, [uv0, uv1, uvp]);

        let right_entry = gables_by_mat
            .entry((lvl_id.clone(), r_fin.to_string(), quant_opt_color(r_col)))
            .or_insert_with(|| (MeshBuilder::new(), r_col));
        right_entry.0.push_tri(r1, r0, rp, [uv1, uv0, uvp]);

        let edge_entry = gables_by_mat
            .entry((lvl_id, ext_fin.to_string(), quant_opt_color(ext_col)))
            .or_insert_with(|| (MeshBuilder::new(), ext_col));
        if (lp - l0).length_squared() > 1e-8 {
            edge_entry.0.push_quad(r0, l0, lp, rp);
        }
        if (lp - l1).length_squared() > 1e-8 {
            edge_entry.0.push_quad(l1, r1, rp, lp);
        }
        if (l1 - l0).length_squared() > 1e-8 {
            edge_entry.0.push_quad(r0, r1, l1, l0);
        }
    }

    for ((lvl_id, finish, _col_key), (mb, color)) in gables_by_mat {
        if let Some(p) = mb.into_part(
            &roof.id,
            "roof",
            &lvl_id,
            "GableInfill",
            PartFlags {
                is_roof_or_ceiling: false,
                is_wall: true,
            },
            wall_finish_material(&finish, color),
        ) {
            parts.push(p);
        }
    }
}

fn emit_footer_mesh(footer: &FooterIR, parts: &mut Vec<MeshPart>) {
    let mut mb = MeshBuilder::new();
    // Tuck footer top 3mm below finished floor plane to prevent Z-fighting with ground-floor slabs
    // across doorway thresholds and along interior wall edges.
    let z_top = footer.z_top_m as f32 - 0.003;
    let z_bot = (footer.z_top_m as f32 - (footer.depth_m as f32).max(0.05)).min(z_top - 0.02);
    mb.push_extruded_polygon(&footer.footprint_m, &[], z_bot, z_top);
    if let Some(p) = mb.into_part(
        &footer.id,
        "footer",
        &footer.level_id,
        "Footer",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: false,
        },
        concrete_material(),
    ) {
        parts.push(p);
    }
}

fn emit_rim_band_mesh(rim: &RimBandIR, ext_finish: &str, parts: &mut Vec<MeshPart>) {
    let mut mb = MeshBuilder::new();
    let raw_bot = rim.z_bottom_m as f32;
    let raw_top = raw_bot + (rim.height_m as f32).max(0.02);
    // Tuck structural rim bands 2mm off upper floor and lower ceiling planes to avoid Z-fighting,
    // while keeping exterior porch siding extensions flush.
    let (z_bot, z_top) = if rim.id.starts_with("porch_ext:") {
        (raw_bot, raw_top)
    } else {
        let bt = (raw_bot + 0.002).min(raw_top - 0.01);
        let tp = (raw_top - 0.002).max(bt + 0.01);
        (bt, tp)
    };
    mb.push_extruded_polygon(&rim.footprint_m, &[], z_bot, z_top);
    let fin = if rim.finish.is_empty() {
        ext_finish
    } else {
        &rim.finish
    };
    if let Some(p) = mb.into_part(
        &rim.id,
        "rim_band",
        &rim.level_id,
        "RimBand",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: true,
        },
        wall_finish_material(fin, rim.color),
    ) {
        parts.push(p);
    }
}

fn emit_stair_meshes(stair: &StairIR, parts: &mut Vec<MeshPart>) {
    let mut tread_mb = MeshBuilder::new();
    let mut rail_mb = MeshBuilder::new();

    let w = (stair.width_m as f32).max(0.30);
    let rise = (stair.total_rise_m as f32).max(0.15);
    let n_steps = stair.num_steps.max(1) as usize;
    let riser_h = rise / (n_steps as f32);
    let tread_d = (stair.tread_depth_m as f32).max(0.18);
    let total_run = (stair.total_run_m as f32).max(tread_d);

    // Local stair coords match HB5 transform where origin is bottom-left corner `(loc_m, rot_z_rad)`,
    // flight advances along local +Y (`x in [0..w]`) after -PI/2 offset in SceneIR.
    let loc = Vec3::new(
        stair.loc_m[0] as f32,
        stair.loc_m[1] as f32,
        stair.loc_m[2] as f32,
    );
    let rot_z = stair.rot_z_rad as f32;

    let emit_flight =
        |mb: &mut MeshBuilder, f_orig: Vec3, f_rot: f32, steps: usize, z_start: f32, td: f32| {
            for s in 0..steps {
                let z_top = z_start + ((s + 1) as f32) * riser_h;
                let z_bot = (z_top - riser_h - 0.04).max(z_start);
                let yc = (s as f32 + 0.5) * td;
                mb.push_oriented_box(
                    f_orig,
                    f_rot,
                    Vec3::new(w * 0.5, yc, 0.5 * (z_top + z_bot)),
                    Vec3::new(w, td + 0.015, z_top - z_bot),
                );
            }
        };

    let rail_h = (stair.rail_height_m as f32).max(0.75);

    if stair.stair_type == "l-shaped" {
        let winders_raw = stair
            .winder_count
            .clamp(0, 5)
            .min(n_steps.saturating_sub(2) as i32);
        let winders = winders_raw.max(0) as usize;
        let flight_total = (n_steps as i32 - winders_raw).max(1) as usize;
        let sb = if stair.steps_before_landing > 0
            && (stair.steps_before_landing as usize) < flight_total
        {
            stair.steps_before_landing as usize
        } else {
            flight_total / 2
        };
        let sa = flight_total.saturating_sub(sb);
        let (sb_treads, rb, ra, ld) = if winders > 0 {
            (sb, (sb as f32) * tread_d, (sa as f32) * tread_d, w)
        } else {
            let st1 = sb.saturating_sub(1);
            (
                st1,
                (st1 as f32) * tread_d,
                (sa.saturating_sub(1) as f32) * tread_d,
                (stair.landing_depth_m as f32).max(w),
            )
        };

        emit_flight(&mut tread_mb, loc, rot_z, sb_treads, 0.0, tread_d);
        let z_land = (sb as f32) * riser_h;
        let (sr, cr) = rot_z.sin_cos();
        let to_world = |lx: f32, ly: f32, lz: f32| -> Vec3 {
            loc + Vec3::new(lx * cr - ly * sr, lx * sr + ly * cr, lz)
        };

        if winders == 0 {
            tread_mb.push_oriented_box(
                loc,
                rot_z,
                Vec3::new(w * 0.5, rb + ld * 0.5, z_land - 0.08),
                Vec3::new(w, ld, 0.16),
            );
        } else {
            let bpt = |phi: f32| -> (f32, f32) {
                if phi <= std::f32::consts::FRAC_PI_4 + 1e-6 {
                    (w, w * phi.tan())
                } else {
                    (w / phi.tan(), w)
                }
            };
            for wi in 0..winders {
                let phi_hi = std::f32::consts::FRAC_PI_2 * (1.0 - (wi as f32) / (winders as f32));
                let phi_lo =
                    std::f32::consts::FRAC_PI_2 * (1.0 - ((wi + 1) as f32) / (winders as f32));
                let mut poly_uv = vec![(0.0_f32, 0.0_f32), bpt(phi_hi)];
                if phi_lo < std::f32::consts::FRAC_PI_4 && std::f32::consts::FRAC_PI_4 < phi_hi {
                    poly_uv.push((w, w));
                }
                poly_uv.push(bpt(phi_lo));
                if stair.turn_direction == "right" {
                    for pt in &mut poly_uv {
                        pt.1 = w - pt.1;
                    }
                }
                let pts_2d: Vec<[f64; 2]> = poly_uv
                    .into_iter()
                    .map(|(u_w, v_w)| {
                        let wp = to_world(v_w, rb + u_w, 0.0);
                        [wp.x as f64, wp.y as f64]
                    })
                    .collect();
                let step_idx = sb + wi;
                let z_top = loc.z + ((step_idx + 1) as f32) * riser_h;
                let z_bot = (loc.z + (step_idx as f32) * riser_h - 0.04).max(loc.z);
                tread_mb.push_extruded_polygon(&pts_2d, &[], z_bot, z_top);
            }
        }

        let z_after = z_land + (winders as f32) * riser_h;
        let td2 = if sa > 0 && ra > 0.0 {
            ra / (sa as f32)
        } else {
            tread_d
        };
        if stair.turn_direction == "left" {
            let orig2 = to_world(0.0, rb + ld - w, z_after);
            emit_flight(
                &mut tread_mb,
                orig2,
                rot_z + std::f32::consts::FRAC_PI_2,
                sa,
                0.0,
                td2,
            );
        } else {
            let orig2 = to_world(w, rb + ld, z_after);
            emit_flight(
                &mut tread_mb,
                orig2,
                rot_z - std::f32::consts::FRAC_PI_2,
                sa,
                0.0,
                td2,
            );
        }
    } else if stair.stair_type == "u-shaped" {
        let sb =
            if stair.steps_before_landing > 0 && (stair.steps_before_landing as usize) < n_steps {
                stair.steps_before_landing as usize
            } else {
                n_steps / 2
            };
        let sa = n_steps.saturating_sub(sb);
        let sb_treads = sb.saturating_sub(1);
        let rb = (sb_treads as f32) * tread_d;
        let ra = (sa.saturating_sub(1) as f32) * tread_d;
        let ld = if stair.landing_depth_m > 0.0 {
            stair.landing_depth_m as f32
        } else {
            w
        };
        let well = (stair.inner_radius_m as f32).max(0.0);
        let z_land = (sb as f32) * riser_h;

        emit_flight(&mut tread_mb, loc, rot_z, sb_treads, 0.0, tread_d);
        let (sr, cr) = rot_z.sin_cos();
        let to_world = |lx: f32, ly: f32, lz: f32| -> Vec3 {
            loc + Vec3::new(lx * cr - ly * sr, lx * sr + ly * cr, lz)
        };
        // Local +X is right of Flight 1; left turns advance into negative local X by (-well - w).
        let land_w = w * 2.0 + well;
        let lx_mid = if stair.turn_direction == "left" {
            -0.5 * well
        } else {
            w + 0.5 * well
        };
        tread_mb.push_oriented_box(
            loc,
            rot_z,
            Vec3::new(lx_mid, rb + ld * 0.5, z_land - 0.08),
            Vec3::new(land_w, ld, 0.16),
        );
        let orig2 = if stair.turn_direction == "left" {
            to_world(-well, rb, z_land)
        } else {
            to_world(w * 2.0 + well, rb, z_land)
        };
        let td2 = if sa > 1 && ra > 0.0 {
            ra / (sa as f32)
        } else {
            tread_d
        };
        emit_flight(
            &mut tread_mb,
            orig2,
            rot_z + std::f32::consts::PI,
            sa,
            0.0,
            td2,
        );
    } else if stair.stair_type == "spiral" {
        let inner_r = (stair.inner_radius_m as f32).max(0.08);
        let outer_r = inner_r + w;
        let center = Vec3::new(
            stair.loc_m[0] as f32,
            stair.loc_m[1] as f32,
            stair.loc_m[2] as f32,
        );
        let pole_ring: Vec<[f64; 2]> = (0..20)
            .map(|i| {
                let a = std::f32::consts::TAU * (i as f32) / 20.0;
                [
                    (center.x + inner_r * a.cos()) as f64,
                    (center.y + inner_r * a.sin()) as f64,
                ]
            })
            .collect();
        tread_mb.push_extruded_polygon(&pole_ring, &[], center.z, center.z + rise + rail_h);

        let total_ang = stair.rotation_degrees.to_radians() as f32;
        // In 3D XY (Y-flipped), EstiSketch left-turn (-ang) advances +angle.
        let dir = if stair.turn_direction == "left" {
            1.0
        } else {
            -1.0
        };
        let base_ang = stair.rot_z_rad as f32 + std::f32::consts::FRAC_PI_2;
        for s in 0..n_steps {
            let f0 = (s as f32) / (n_steps as f32);
            let f1 = ((s + 1) as f32) / (n_steps as f32);
            let a0 = base_ang + f0 * total_ang * dir;
            let a1 = base_ang + f1 * total_ang * dir;
            let z_top = (s as f32 + 1.0) * riser_h;
            let p0 = [
                (center.x + inner_r * a0.cos()) as f64,
                (center.y + inner_r * a0.sin()) as f64,
            ];
            let p1 = [
                (center.x + outer_r * a0.cos()) as f64,
                (center.y + outer_r * a0.sin()) as f64,
            ];
            let p2 = [
                (center.x + outer_r * a1.cos()) as f64,
                (center.y + outer_r * a1.sin()) as f64,
            ];
            let p3 = [
                (center.x + inner_r * a1.cos()) as f64,
                (center.y + inner_r * a1.sin()) as f64,
            ];
            tread_mb.push_extruded_polygon(
                &[p0, p1, p2, p3],
                &[],
                center.z + z_top - 0.05,
                center.z + z_top,
            );
        }
    } else {
        let td = (total_run / (n_steps as f32)).max(0.18);
        emit_flight(&mut tread_mb, loc, rot_z, n_steps, 0.0, td);
    }

    // 3D handrails & vertical balusters along solved railing paths
    emit_railing_paths(&mut rail_mb, &stair.railing_paths_m, rail_h);

    if let Some(p) = tread_mb.into_part(
        &stair.id,
        "stair",
        &stair.level_id,
        "Treads",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: false,
        },
        stair_tread_material(),
    ) {
        parts.push(p);
    }
    if let Some(p) = rail_mb.into_part(
        &stair.id,
        "stair",
        &stair.level_id,
        "Railings",
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: false,
        },
        railing_material(),
    ) {
        parts.push(p);
    }
}

/// Emit 3D baluster posts and handrail bars along horizontal or sloped ``paths`` (meters).
fn emit_railing_paths(rail_mb: &mut MeshBuilder, paths: &[Vec<[f64; 3]>], rail_h: f32) {
    for path in paths {
        if path.len() < 2 {
            continue;
        }
        for win in path.windows(2) {
            let a = Vec3::new(win[0][0] as f32, win[0][1] as f32, win[0][2] as f32);
            let b = Vec3::new(win[1][0] as f32, win[1][1] as f32, win[1][2] as f32);
            let span = b - a;
            let hlen = Vec2::new(span.x, span.y).length();
            if hlen <= 1e-4 {
                continue;
            }
            let hr = span.y.atan2(span.x);
            let posts = ((hlen / 0.30).ceil() as usize).max(1);
            for pi in 0..=posts {
                let t = (pi as f32) / (posts as f32);
                let p = a.lerp(b, t);
                rail_mb.push_oriented_box(
                    Vec3::new(p.x, p.y, p.z + rail_h * 0.5),
                    hr,
                    Vec3::ZERO,
                    Vec3::new(0.032, 0.032, rail_h),
                );
            }
            let mid = 0.5 * (a + b) + Vec3::new(0.0, 0.0, rail_h);
            let seg_len = span.length();
            let dir = span.normalize();
            let side = Vec3::new(-dir.y, dir.x, 0.0).normalize_or_zero();
            let up = side.cross(dir).normalize_or_zero();
            let hw = 0.025f32;
            let hh = 0.025f32;
            let half = dir * (seg_len * 0.5);
            let a0 = mid - half - side * hw - up * hh;
            let a1 = mid - half + side * hw - up * hh;
            let a2 = mid - half + side * hw + up * hh;
            let a3 = mid - half - side * hw + up * hh;
            let b0 = mid + half - side * hw - up * hh;
            let b1 = mid + half + side * hw - up * hh;
            let b2 = mid + half + side * hw + up * hh;
            let b3 = mid + half - side * hw + up * hh;
            rail_mb.push_quad(a0, a1, b1, b0);
            rail_mb.push_quad(a3, b3, b2, a2);
            rail_mb.push_quad(a0, b0, b3, a3);
            rail_mb.push_quad(a1, a2, b2, b1);
        }
    }
}

/// Emit procedural 3D column shaft and optional base-trim / capital collars (meters).
fn emit_column_meshes(col: &ColumnIR, parts: &mut Vec<MeshPart>) {
    let h = (col.height_m as f32).max(0.05);
    let w = (col.width_m as f32).max(0.02);
    let shape = col.shape.as_str();
    let d = if shape == "square" || shape == "round" {
        w
    } else {
        (col.depth_m as f32).max(0.02)
    };
    let origin = Vec3::new(
        col.loc_m[0] as f32,
        col.loc_m[1] as f32,
        col.loc_m[2] as f32,
    );
    let rot = col.rot_z_rad as f32;
    let flags = PartFlags::default();

    let mut shaft = MeshBuilder::new();
    if shape == "round" {
        let r = w * 0.5;
        shaft.push_cylinder(origin, rot, Vec3::ZERO, [r, r], h, 24);
    } else {
        shaft.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h * 0.5),
            Vec3::new(w, d, h),
            0.008,
        );
    }
    if let Some(p) = shaft.into_part(
        &col.id,
        "column",
        &col.level_id,
        "Shaft",
        flags,
        column_material(&col.material, col.color),
    ) {
        parts.push(p);
    }

    if col.has_base_trim {
        let plinth_h = (h * 0.08).clamp(0.06, 0.14);
        let extra = 0.05_f32;
        let mut base_mb = MeshBuilder::new();
        if shape == "round" {
            base_mb.push_cylinder(
                origin,
                rot,
                Vec3::ZERO,
                [w * 0.5 + extra * 0.5, w * 0.5 + extra * 0.35],
                plinth_h,
                24,
            );
        } else {
            base_mb.push_beveled_box(
                origin,
                rot,
                Vec3::new(0.0, 0.0, plinth_h * 0.5),
                Vec3::new(w + extra, d + extra, plinth_h),
                0.006,
            );
        }
        if let Some(p) = base_mb.into_part(
            &col.id,
            "column",
            &col.level_id,
            "BaseTrim",
            flags,
            trim_material(),
        ) {
            parts.push(p);
        }
    }

    if col.has_capital {
        let cap_h = (h * 0.07).clamp(0.05, 0.12);
        let extra = 0.06_f32;
        let mut cap_mb = MeshBuilder::new();
        if shape == "round" {
            cap_mb.push_cylinder(
                origin,
                rot,
                Vec3::new(0.0, 0.0, h - cap_h),
                [w * 0.5 + extra * 0.35, w * 0.5 + extra * 0.5],
                cap_h,
                24,
            );
        } else {
            cap_mb.push_beveled_box(
                origin,
                rot,
                Vec3::new(0.0, 0.0, h - cap_h * 0.5),
                Vec3::new(w + extra, d + extra, cap_h),
                0.006,
            );
        }
        if let Some(p) = cap_mb.into_part(
            &col.id,
            "column",
            &col.level_id,
            "Capital",
            flags,
            trim_material(),
        ) {
            parts.push(p);
        }
    }
}

/// Emit procedural 3D beam geometry (rectangular, wide-flange I-beam, or cased box in meters).
fn emit_beam_meshes(beam: &BeamIR, parts: &mut Vec<MeshPart>) {
    let p0 = Vec2::new(beam.start_m[0] as f32, beam.start_m[1] as f32);
    let p1 = Vec2::new(beam.end_m[0] as f32, beam.end_m[1] as f32);
    let delta = p1 - p0;
    let span = delta.length();
    if span <= 1e-4 {
        return;
    }
    let dir = delta / span;
    let cs = (beam.cantilever_start_m as f32).max(0.0);
    let ce = (beam.cantilever_end_m as f32).max(0.0);
    let eff_p0 = p0 - dir * cs;
    let eff_p1 = p1 + dir * ce;
    let total_len = (eff_p1 - eff_p0).length();
    if total_len <= 1e-4 {
        return;
    }

    let mid = (eff_p0 + eff_p1) * 0.5;
    let rot = dir.y.atan2(dir.x);
    let origin = Vec3::new(mid.x, mid.y, beam.elevation_m as f32);
    let w = (beam.width_m as f32).max(0.02);
    let d = (beam.depth_m as f32).max(0.02);
    let flags = PartFlags::default();
    let mat = beam_material(&beam.material, beam.color);
    let profile = beam.profile.as_str();

    let mut body = MeshBuilder::new();
    if profile == "i_beam" {
        let flange_t = (d * 0.14).clamp(0.012, 0.035).min(d * 0.4);
        let web_t = (w * 0.22).clamp(0.010, 0.035).min(w * 0.6);
        let web_h = (d - 2.0 * flange_t).max(0.01);
        // Bottom flange
        body.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, flange_t * 0.5),
            Vec3::new(total_len, w, flange_t),
            0.002,
        );
        // Top flange
        body.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, d - flange_t * 0.5),
            Vec3::new(total_len, w, flange_t),
            0.002,
        );
        // Central web
        body.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, d * 0.5),
            Vec3::new(total_len, web_t, web_h),
            0.001,
        );
    } else {
        body.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, d * 0.5),
            Vec3::new(total_len, w, d),
            0.004,
        );
    }

    if let Some(p) = body.into_part(&beam.id, "beam", &beam.level_id, "Body", flags, mat) {
        parts.push(p);
    }

    if profile == "box" {
        let mut trim_mb = MeshBuilder::new();
        let trim_h = (d * 0.08).clamp(0.014, 0.030);
        trim_mb.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, trim_h * 0.5),
            Vec3::new(total_len + 0.02, w + 0.024, trim_h),
            0.003,
        );
        if let Some(p) = trim_mb.into_part(
            &beam.id,
            "beam",
            &beam.level_id,
            "Trim",
            flags,
            trim_material(),
        ) {
            parts.push(p);
        }
    }
}

/// Emit procedural 3D guardrail/railing posts, rails, and style-specific infill (meters).
fn emit_railing_meshes(rail: &RailingIR, parts: &mut Vec<MeshPart>) {
    let p0 = Vec2::new(rail.start_m[0] as f32, rail.start_m[1] as f32);
    let p1 = Vec2::new(rail.end_m[0] as f32, rail.end_m[1] as f32);
    let delta = p1 - p0;
    let span = delta.length();
    if span <= 1e-4 {
        return;
    }

    let rot = delta.y.atan2(delta.x);
    let mid = (p0 + p1) * 0.5;
    let z0 = rail.elevation_m as f32;
    let h = (rail.height_m as f32).clamp(0.30, 2.20);
    let rw = (rail.rail_width_m as f32).max(0.035);
    let ps = (rail.post_size_m as f32).max(0.035);
    let post_step = (rail.post_spacing_m as f32).max(0.30);
    let infill_step = (rail.baluster_spacing_m as f32).max(0.038);
    let bottom_gap = (rail.bottom_clearance_m as f32).clamp(0.0, h * 0.4);
    let style = rail.style.trim().to_lowercase();
    let flags = PartFlags::default();
    let mat = railing_custom_material(&rail.material, rail.color);

    let mut body = MeshBuilder::new();

    if style == "solid_half_wall" {
        // Solid framed guard wall with overhanging top cap rail
        let cap_h = 0.045f32.min(h * 0.15);
        let wall_h = (h - cap_h).max(0.10);
        let origin = Vec3::new(mid.x, mid.y, z0);
        body.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, wall_h * 0.5),
            Vec3::new(span, rw, wall_h),
            0.004,
        );
        body.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h - cap_h * 0.5),
            Vec3::new(span + 0.02, rw + 0.03, cap_h),
            0.004,
        );
        if let Some(p) = body.into_part(&rail.id, "railing", &rail.level_id, "Body", flags, mat) {
            parts.push(p);
        }
        return;
    }

    // Structural posts + caps
    let num_bays = ((span / post_step).ceil() as usize).max(1);
    let post_h = h + 0.02;
    let cap_h = 0.024f32;
    for idx in 0..=num_bays {
        if idx == 0 && !rail.include_start_post {
            continue;
        }
        if idx == num_bays && !rail.include_end_post {
            continue;
        }
        let t = (idx as f32) / (num_bays as f32);
        let pt = p0.lerp(p1, t);
        let post_origin = Vec3::new(pt.x, pt.y, z0);
        body.push_beveled_box(
            post_origin,
            rot,
            Vec3::new(0.0, 0.0, post_h * 0.5),
            Vec3::new(ps, ps, post_h),
            0.003,
        );
        body.push_beveled_box(
            post_origin,
            rot,
            Vec3::new(0.0, 0.0, post_h + cap_h * 0.45),
            Vec3::new(ps + 0.02, ps + 0.02, cap_h),
            0.003,
        );
    }

    // Top handrail + bottom rail
    let top_rail_h = 0.042f32.min(h * 0.15);
    let bot_rail_h = 0.034f32.min(h * 0.12);
    let top_z = h - top_rail_h * 0.5;
    let bot_z = bottom_gap + bot_rail_h * 0.5;
    let mid_origin = Vec3::new(mid.x, mid.y, z0);

    body.push_beveled_box(
        mid_origin,
        rot,
        Vec3::new(0.0, 0.0, top_z),
        Vec3::new(span, rw, top_rail_h),
        0.004,
    );
    if style != "cable" {
        body.push_beveled_box(
            mid_origin,
            rot,
            Vec3::new(0.0, 0.0, bot_z),
            Vec3::new(span, rw * 0.78, bot_rail_h),
            0.003,
        );
    }

    let clear_bot = if style == "cable" {
        bottom_gap.max(0.06)
    } else {
        bot_z + bot_rail_h * 0.5
    };
    let clear_top = top_z - top_rail_h * 0.5;
    let infill_h = (clear_top - clear_bot).max(0.05);

    if style == "horizontal_slat" {
        let slat_step = infill_step.max(0.09);
        let slat_count = ((infill_h / slat_step).floor() as usize).max(1);
        for si in 1..=slat_count {
            let frac = (si as f32) / ((slat_count + 1) as f32);
            let sz = clear_bot + infill_h * frac;
            body.push_beveled_box(
                mid_origin,
                rot,
                Vec3::new(0.0, 0.0, sz),
                Vec3::new(span, (rw * 0.35).max(0.018), 0.024),
                0.002,
            );
        }
    } else if style == "baluster" {
        let dir = delta / span;
        let bal_step = infill_step.max(0.06);
        let bal_w = (rw * 0.36).clamp(0.018, 0.032);
        let count = (span / bal_step).floor() as usize;
        for bi in 1..count {
            let dist = (bi as f32) * bal_step;
            if dist <= ps * 0.6 || (span - dist) <= ps * 0.6 {
                continue;
            }
            let bp = p0 + dir * dist;
            body.push_beveled_box(
                Vec3::new(bp.x, bp.y, z0),
                rot,
                Vec3::new(0.0, 0.0, clear_bot + infill_h * 0.5),
                Vec3::new(bal_w, bal_w, infill_h),
                0.001,
            );
        }
    }

    if let Some(p) = body.into_part(&rail.id, "railing", &rail.level_id, "Body", flags, mat) {
        parts.push(p);
    }

    if style == "cable" {
        let mut cable_mb = MeshBuilder::new();
        let cable_step = infill_step.max(0.075);
        let cable_count = ((infill_h / cable_step).floor() as usize).max(3);
        for ci in 0..cable_count {
            let frac = (ci as f32 + 0.5) / (cable_count as f32);
            let cz = clear_bot + infill_h * frac;
            cable_mb.push_oriented_box(
                mid_origin,
                rot,
                Vec3::new(0.0, 0.0, cz),
                Vec3::new(span, 0.010, 0.010),
            );
        }
        if let Some(p) = cable_mb.into_part(
            &rail.id,
            "railing",
            &rail.level_id,
            "Cables",
            flags,
            cable_metal_material(),
        ) {
            parts.push(p);
        }
    } else if style == "glass" {
        let mut glass_mb = MeshBuilder::new();
        let glass_t = 0.016f32;
        let glass_len = (span - ps).max(span * 0.85);
        glass_mb.push_beveled_box(
            mid_origin,
            rot,
            Vec3::new(0.0, 0.0, clear_bot + infill_h * 0.5),
            Vec3::new(glass_len, glass_t, infill_h),
            0.001,
        );
        if let Some(p) = glass_mb.into_part(
            &rail.id,
            "railing",
            &rail.level_id,
            "Glass",
            flags,
            glass_material(),
        ) {
            parts.push(p);
        }
    }
}

fn framing_material(member: &FramingMemberIR) -> MaterialDef {
    let (name, default_rgb, roughness, metallic, style) =
        match member.material.trim().to_ascii_lowercase().as_str() {
            "pt_wood" | "pt" | "treated" => (
                "Framing PT Wood",
                [0.46, 0.56, 0.40],
                0.80,
                0.0,
                MaterialStyle::Wood,
            ),
            "lvl" | "glulam" | "engineered" => (
                "Framing LVL",
                [0.76, 0.56, 0.30],
                0.72,
                0.0,
                MaterialStyle::WoodFine,
            ),
            "concrete" => (
                "Framing Concrete",
                [0.64, 0.64, 0.62],
                0.88,
                0.0,
                MaterialStyle::Concrete,
            ),
            "steel" | "metal" => (
                "Framing Steel",
                [0.34, 0.37, 0.40],
                0.38,
                0.82,
                MaterialStyle::BrushedMetal,
            ),
            _ => (
                "Framing SPF",
                [0.83, 0.71, 0.52],
                0.78,
                0.0,
                MaterialStyle::Wood,
            ),
        };
    let rgb = match member.color {
        Some(c) => [c[0] as f32, c[1] as f32, c[2] as f32],
        None => default_rgb,
    };
    MaterialDef {
        name: name.to_string(),
        base_color: [rgb[0], rgb[1], rgb[2], 1.0],
        roughness,
        metallic,
        style,
        pattern_scale: 1.0,
        ..MaterialDef::default()
    }
}

/// Build an oriented prism or cylinder [`MeshPart`] for one generic [`FramingMemberIR`].
///
/// Uses centered **meters** (Z-up) and keeps `is_wall = false` and `is_roof_or_ceiling = false`
/// so ghost-shell transparency and roof auto-hide never hide structural framing.
pub fn mesh_framing_member(member: &FramingMemberIR) -> Option<MeshPart> {
    let start = Vec3::new(
        member.start_m[0] as f32,
        member.start_m[1] as f32,
        member.start_m[2] as f32,
    );
    let end = Vec3::new(
        member.end_m[0] as f32,
        member.end_m[1] as f32,
        member.end_m[2] as f32,
    );
    let delta = end - start;
    let len = delta.length();
    if !len.is_finite() || len < 1e-4 {
        return None;
    }
    let axis = delta / len;
    let (c, s) = (member.roll_rad as f32).cos_sin_or_fallback();
    let (side, up) = if axis.z.abs() > 0.99 {
        (Vec3::new(c, s, 0.0), Vec3::new(-s, c, 0.0))
    } else {
        let side0 = axis.cross(Vec3::Z).normalize_or_zero();
        let up0 = side0.cross(axis).normalize_or_zero();
        (side0 * c + up0 * s, -side0 * s + up0 * c)
    };

    let mut mb = MeshBuilder::new();
    let is_cyl = member.shape.trim().eq_ignore_ascii_case("cylinder");
    if is_cyl {
        let r = (member.width_m as f32 * 0.5).max(0.005);
        let segs: usize = 16;
        let mut ring0 = Vec::with_capacity(segs);
        let mut ring1 = Vec::with_capacity(segs);
        for i in 0..segs {
            let ang = (i as f32 / segs as f32) * std::f32::consts::TAU;
            let offset = (side * ang.cos() + up * ang.sin()) * r;
            ring0.push(start + offset);
            ring1.push(end + offset);
        }
        for i in 0..segs {
            let j = (i + 1) % segs;
            let u0 = i as f32 / segs as f32;
            let u1 = (i + 1) as f32 / segs as f32;
            mb.push_quad_uv(
                [ring0[i], ring0[j], ring1[j], ring1[i]],
                [[u0, 0.0], [u1, 0.0], [u1, len], [u0, len]],
            );
            mb.push_tri(
                start,
                ring0[j],
                ring0[i],
                [[0.5, 0.5], [0.0, 0.0], [1.0, 0.0]],
            );
            mb.push_tri(
                end,
                ring1[i],
                ring1[j],
                [[0.5, 0.5], [0.0, 0.0], [1.0, 0.0]],
            );
        }
    } else {
        let hw = (member.width_m as f32 * 0.5).max(0.002);
        let hd = (member.depth_m as f32 * 0.5).max(0.002);
        let s_off = side * hw;
        let u_off = up * hd;
        let p00 = start - s_off - u_off;
        let p10 = start + s_off - u_off;
        let p11 = start + s_off + u_off;
        let p01 = start - s_off + u_off;
        let q00 = end - s_off - u_off;
        let q10 = end + s_off - u_off;
        let q11 = end + s_off + u_off;
        let q01 = end - s_off + u_off;

        // Outward-facing quads verified against (axis, side, up) right-handedness
        mb.push_quad(p10, p11, q11, q10); // +side
        mb.push_quad(p01, p00, q00, q01); // -side
        mb.push_quad(p11, p01, q01, q11); // +up
        mb.push_quad(p00, p10, q10, q00); // -up
        mb.push_quad(p00, p01, p11, p10); // -axis cap (start)
        mb.push_quad(q10, q11, q01, q00); // +axis cap (end)
    }

    let sub_part = if member.role.is_empty() {
        "framing"
    } else {
        member.role.as_str()
    };
    mb.into_part(
        &member.id,
        "framing_member",
        &member.level_id,
        sub_part,
        PartFlags {
            is_roof_or_ceiling: false,
            is_wall: false,
        },
        framing_material(member),
    )
}

trait CosSinHelper {
    fn cos_sin_or_fallback(self) -> (f32, f32);
}

impl CosSinHelper for f32 {
    fn cos_sin_or_fallback(self) -> (f32, f32) {
        if self.is_finite() {
            (self.cos(), self.sin())
        } else {
            (1.0, 0.0)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::scene_ir::{
        GableInfillIR, LevelIR, OpeningCutIR, OpeningIR, RoofFacetIR, SceneIR, SunIR,
        SCENE_IR_SCHEMA_VERSION,
    };

    fn rich_scene() -> SceneIR {
        SceneIR {
            schema_version: SCENE_IR_SCHEMA_VERSION,
            plan_center_in: [120.0, 120.0],
            sun: SunIR::default(),
            levels: vec![LevelIR {
                id: "lvl_1".into(),
                name: "Level 1".into(),
                elevation_m: 0.0,
                height_m: 2.4384,
                floor_thickness_m: 0.254,
            }],
            walls: vec![WallIR {
                id: "w_south".into(),
                level_id: "lvl_1".into(),
                layer_id: "layer_0".into(),
                visible: true,
                locked: false,
                segments: vec![WallSegmentIR {
                    seg_index: 0,
                    start_m: [-3.0, -2.0],
                    end_m: [3.0, -2.0],
                    thickness_m: 0.14,
                    height_start_m: 2.4384,
                    height_end_m: 3.2,
                    left_angle_rad: std::f64::consts::FRAC_PI_4,
                    right_angle_rad: std::f64::consts::FRAC_PI_4,
                    exterior: true,
                    left_finish: "Drywall".into(),
                    right_finish: "Hardie Lap Siding".into(),
                    left_color: None,
                    right_color: None,
                    left_baseboard: true,
                    right_baseboard: false,
                    opening_cuts: vec![
                        OpeningCutIR {
                            opening_id: "door_1".into(),
                            x0_m: 1.0,
                            x1_m: 1.9144,
                            z0_m: 0.0,
                            z1_m: 2.032,
                        },
                        OpeningCutIR {
                            opening_id: "win_1".into(),
                            x0_m: 3.5,
                            x1_m: 4.5,
                            z0_m: 0.9,
                            z1_m: 2.0,
                        },
                    ],
                    ..Default::default()
                }],
                custom_3d_override: None,
            }],
            openings: vec![
                OpeningIR {
                    id: "door_1".into(),
                    kind: "door".into(),
                    host_wall_id: "w_south".into(),
                    host_seg_index: 0,
                    x_local_m: 1.0,
                    z_local_m: 0.0,
                    width_m: 0.9144,
                    depth_m: 0.14,
                    height_m: 2.032,
                    style: "entry_lite_half".into(),
                    swing: "left".into(),
                    orientation: "inswing".into(),
                    ..Default::default()
                },
                OpeningIR {
                    id: "win_1".into(),
                    kind: "window".into(),
                    host_wall_id: "w_south".into(),
                    host_seg_index: 0,
                    x_local_m: 3.5,
                    z_local_m: 0.9,
                    width_m: 1.0,
                    depth_m: 0.14,
                    height_m: 1.1,
                    style: "sliding".into(),
                    swing: "".into(),
                    orientation: "".into(),
                    ..Default::default()
                },
            ],
            rooms: vec![RoomIR {
                id: "room_1".into(),
                level_id: "lvl_1".into(),
                name: "Living".into(),
                outer_m: vec![[-3.0, -2.0], [3.0, -2.0], [3.0, 2.0], [-3.0, 2.0]],
                floor_outer_m: vec![],
                floor_holes_m: vec![vec![[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]],
                ceiling_holes_m: vec![],
                ceiling_facets_m: vec![],
                z_top_m: 0.0,
                thickness_m: 0.254,
                ceiling_z_m: 2.4384,
                floor_pattern: "wood_plank".into(),
                pattern_rotation_deg: 0.0,
                pattern_scale: 1.0,
                ceiling_pattern: String::new(),
                ceiling_pattern_rotation_deg: 0.0,
                ceiling_pattern_scale: 1.0,
                ceiling_color: None,
                guardrail_paths_m: vec![],
                guardrail_height_m: 0.9144,
                ceiling_slab_top_m: 0.0,
                ceiling_tray_inner_m: vec![],
                ceiling_gable_walls_m: vec![],
            }],
            roofs: vec![RoofIR {
                id: "roof_1".into(),
                level_id: "lvl_1".into(),
                material: "asphalt_shingle".into(),
                thickness_m: 0.20,
                facets: vec![RoofFacetIR {
                    vertices_m: vec![
                        [-3.3, -2.3, 2.4384],
                        [3.3, -2.3, 2.4384],
                        [3.3, 0.0, 3.6],
                        [-3.3, 0.0, 3.6],
                    ],
                    pitch_rise: 6.0,
                }],
                gable_infills: vec![GableInfillIR {
                    p_start_m: [-3.0, -2.0],
                    p_end_m: [-3.0, 2.0],
                    p_peak_m: [-3.0, 0.0],
                    z_base_m: 2.4384,
                    z_end_m: None,
                    z_peak_m: 3.6,
                    thickness_m: 0.14,
                    finish: "Siding".into(),
                    level_id: "lvl_1".into(),
                    color: None,
                    left_finish: String::new(),
                    right_finish: String::new(),
                    left_color: None,
                    right_color: None,
                }],
            }],
            footers: vec![FooterIR {
                id: "footer_1".into(),
                level_id: "lvl_1".into(),
                footprint_m: vec![[-3.2, -2.2], [3.2, -2.2], [3.2, -1.8], [-3.2, -1.8]],
                z_top_m: 0.0,
                depth_m: 0.20,
            }],
            rim_bands: vec![RimBandIR {
                id: "rim_1".into(),
                level_id: "lvl_1".into(),
                footprint_m: vec![[-3.0, -2.0], [3.0, -2.0], [3.0, -1.86], [-3.0, -1.86]],
                z_bottom_m: -0.25,
                height_m: 0.25,
                finish: String::new(),
                color: None,
            }],
            stairs: vec![StairIR {
                id: "stair_1".into(),
                level_id: "lvl_1".into(),
                stair_type: "straight".into(),
                loc_m: [0.0, 0.0, 0.0],
                rot_z_rad: 0.0,
                width_m: 0.9144,
                total_rise_m: 2.69,
                num_steps: 14,
                tread_depth_m: 0.2794,
                total_run_m: 3.63,
                turn_direction: "left".into(),
                landing_depth_m: 0.9144,
                steps_before_landing: 7,
                winder_count: 0,
                inner_radius_m: 0.15,
                rotation_degrees: 270.0,
                has_left_rail: true,
                has_right_rail: false,
                rail_height_m: 0.9144,
                railing_paths_m: vec![vec![[0.0, 0.0, 0.0], [0.0, 3.63, 2.69]]],
            }],
            fixtures: vec![crate::scene_ir::FixtureIR {
                id: "cab_1".into(),
                level_id: "lvl_1".into(),
                symbol_type: "base_cabinet".into(),
                category: "kitchen".into(),
                loc_m: [-2.0, 1.0, 0.0],
                rot_z_rad: 0.0,
                width_m: 0.76,
                depth_m: 0.61,
                height_m: 0.876,
                has_countertop: true,
                countertop_overhang_m: 0.038,
                countertop_thickness_m: 0.038,
                countertop_material: "quartz".into(),
                has_backsplash: true,
                fill_color: None,
                countertop_color: None,
                material_overrides: std::collections::HashMap::new(),
                custom_glb_path: None,
                shower_specs: None,
            }],
            columns: vec![],
            beams: vec![],
            railings: vec![],
            custom_assets: vec![],
            framing_members: vec![],
        }
    }

    #[test]
    fn builds_structural_and_architectural_meshes() {
        let mut state = SceneState::new();
        state.load_scene(rich_scene()).expect("valid scene");
        let built = build_scene_mesh(&state);
        let stats = built.stats();
        assert!(stats.part_count >= 12);
        assert!(stats.vertex_count > 100);
        assert!(stats.triangle_count > 80);
        for p in &built.parts {
            assert_eq!(p.indices.len() % 3, 0);
            for &idx in &p.indices {
                assert!((idx as usize) < p.vertices.len());
            }
        }
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_kind == "wall" && p.sub_part == "Reveal"));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_kind == "wall" && p.sub_part == "Baseboard"));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_kind == "opening" && p.material.transparent));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_kind == "roof" && p.sub_part == "GableInfill"));
    }

    #[test]
    fn wall_outside_corner_miters_to_exact_point() {
        let mut scene = rich_scene();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();
        scene.openings.clear();
        scene.walls = vec![
            WallIR {
                id: "w_a".into(),
                level_id: "lvl_1".into(),
                layer_id: "layer_0".into(),
                visible: true,
                locked: false,
                segments: vec![WallSegmentIR {
                    seg_index: 0,
                    start_m: [-3.0, 0.0],
                    end_m: [0.0, 0.0],
                    thickness_m: 0.15,
                    height_start_m: 2.4,
                    height_end_m: 2.4,
                    left_angle_rad: 0.0,
                    right_angle_rad: std::f64::consts::FRAC_PI_4,
                    exterior: true,
                    left_finish: "Drywall".into(),
                    right_finish: "Siding".into(),
                    left_color: None,
                    right_color: None,
                    left_baseboard: false,
                    right_baseboard: false,
                    opening_cuts: vec![],
                    ..Default::default()
                }],
                custom_3d_override: None,
            },
            WallIR {
                id: "w_b".into(),
                level_id: "lvl_1".into(),
                layer_id: "layer_0".into(),
                visible: true,
                locked: false,
                segments: vec![WallSegmentIR {
                    seg_index: 0,
                    start_m: [0.0, 0.0],
                    end_m: [0.0, -3.0],
                    thickness_m: 0.15,
                    height_start_m: 2.4,
                    height_end_m: 2.4,
                    left_angle_rad: -std::f64::consts::FRAC_PI_4,
                    right_angle_rad: 0.0,
                    exterior: true,
                    left_finish: "Drywall".into(),
                    right_finish: "Siding".into(),
                    left_color: None,
                    right_color: None,
                    left_baseboard: false,
                    right_baseboard: false,
                    opening_cuts: vec![],
                    ..Default::default()
                }],
                custom_3d_override: None,
            },
        ];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let has_corner = |wall_id: &str, sub_part: &str, tx: f32, ty: f32| {
            built.parts.iter().any(|p| {
                p.entity_id == wall_id
                    && p.sub_part == sub_part
                    && p.vertices
                        .iter()
                        .any(|v| (v.pos[0] - tx).abs() < 1e-4 && (v.pos[1] - ty).abs() < 1e-4)
            })
        };
        assert!(
            has_corner("w_a", "RightFace", 0.075, 0.075),
            "Wall A outer face missed centered miter point (0.075, 0.075)"
        );
        assert!(
            has_corner("w_b", "RightFace", 0.075, 0.075),
            "Wall B outer face missed centered miter point (0.075, 0.075)"
        );
        assert!(
            has_corner("w_a", "LeftFace", -0.075, -0.075),
            "Wall A inner face missed centered miter point (-0.075, -0.075)"
        );
        assert!(
            has_corner("w_b", "LeftFace", -0.075, -0.075),
            "Wall B inner face missed centered miter point (-0.075, -0.075)"
        );
    }

    #[test]
    fn roof_deck_extrudes_upward_above_eave_plate() {
        let mut state = SceneState::new();
        state.load_scene(rich_scene()).unwrap();
        let built = build_scene_mesh(&state);
        let roof_part = built
            .parts
            .iter()
            .find(|p| p.entity_kind == "roof" && p.sub_part == "RoofDeck")
            .expect("roof deck");
        assert!((roof_part.z_min_m - 2.4384).abs() < 1e-3);
        assert!(roof_part.z_max_m >= 3.6 + 0.19);
    }

    #[test]
    fn cabinet_run_merges_adjacent_countertops() {
        let mut scene = rich_scene();
        scene.fixtures = (0..3)
            .map(|i| crate::scene_ir::FixtureIR {
                id: format!("cab_{i}"),
                level_id: "lvl_1".into(),
                symbol_type: "base_cabinet".into(),
                category: "kitchen_cabinet".into(),
                loc_m: [(i as f64) * 0.61, 1.0, 0.0],
                rot_z_rad: 0.0,
                width_m: 0.61,
                depth_m: 0.61,
                height_m: 0.876,
                has_countertop: true,
                countertop_overhang_m: 0.038,
                countertop_thickness_m: 0.038,
                countertop_material: "quartz".into(),
                has_backsplash: true,
                fill_color: None,
                countertop_color: None,
                material_overrides: std::collections::HashMap::new(),
                custom_glb_path: None,
                shower_specs: None,
            })
            .collect();
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let ct_parts: Vec<&MeshPart> = built
            .parts
            .iter()
            .filter(|p| p.sub_part == "RunCountertop")
            .collect();
        assert_eq!(ct_parts.len(), 1);
    }

    #[test]
    fn all_door_and_window_styles_emit_parts() {
        let styles = [
            ("door", "single"),
            ("door", "double"),
            ("door", "entry_lite_half"),
            ("door", "entry_lite_full"),
            ("door", "sliding"),
            ("door", "pocket"),
            ("door", "bi-fold"),
            ("door", "frame"),
            ("door", "garage"),
            ("window", "fixed"),
            ("window", "sliding"),
            ("window", "double-hung"),
            ("window", "casement"),
            ("window", "awning"),
        ];
        for (idx, (kind, style)) in styles.iter().enumerate() {
            let mut scene = rich_scene();
            scene.openings = vec![crate::scene_ir::OpeningIR {
                id: format!("op_{idx}"),
                kind: (*kind).into(),
                host_wall_id: "w_south".into(),
                host_seg_index: 0,
                x_local_m: 1.0,
                z_local_m: if *kind == "door" { 0.0 } else { 0.9 },
                width_m: if *style == "garage" { 2.4 } else { 1.0 },
                depth_m: 0.14,
                height_m: if *kind == "door" { 2.0 } else { 1.1 },
                style: (*style).into(),
                swing: "left".into(),
                orientation: "inswing".into(),
                ..Default::default()
            }];
            let mut state = SceneState::new();
            state.load_scene(scene).unwrap();
            let built = build_scene_mesh(&state);
            assert!(
                built
                    .parts
                    .iter()
                    .any(|p| p.entity_kind == "opening" && p.sub_part == "Frame"),
                "Missing frame for {kind}:{style}"
            );
        }
    }

    #[test]
    fn all_fixture_symbols_produce_multi_part_geometry() {
        let symbols = [
            "base_cabinet",
            "base_drawer_cabinet",
            "sink_base_cabinet",
            "corner_base_cabinet",
            "upper_cabinet",
            "corner_upper_cabinet",
            "tall_pantry",
            "island_cabinet",
            "vanity_single",
            "vanity_double",
            "toilet",
            "bathtub",
            "shower_square",
            "shower_corner",
            "custom_tile_shower",
            "pedestal_sink",
            "kitchen_sink_single",
            "kitchen_sink_double",
            "utility_sink",
            "refrigerator",
            "range_stove",
            "cooktop",
            "wall_oven",
            "dishwasher",
            "range_hood",
            "microwave",
            "washer",
            "dryer",
            "water_heater",
            "furnace",
            "air_conditioner",
            "recessed_light",
            "recessed_light_wet",
            "ceiling_light",
            "wall_sconce",
            "exhaust_fan",
            "sofa",
            "loveseat",
            "armchair",
            "coffee_table",
            "end_table",
            "tv_console",
            "bed_king",
            "bed_queen",
            "bed_twin",
            "nightstand",
            "dresser",
            "dining_table",
            "dining_chair",
            "desk",
            "office_chair",
            "bookshelf",
            "outlet_duplex",
            "outlet_gfci",
            "outlet_quad",
            "outlet_240v",
            "outlet_weatherproof",
            "outlet_floor",
            "switch_single",
            "switch_3way",
            "switch_dimmer",
            "electrical_panel",
            "electrical_subpanel",
            "ceiling_fan",
            "pendant_light",
            "chandelier",
            "exterior_wall_light",
            "smoke_detector",
            "hvac_supply_floor",
            "hvac_supply_ceiling",
            "hvac_supply_wall",
            "hvac_return_wall",
            "hvac_return_ceiling",
            "thermostat_wall",
            "mini_split_indoor",
        ];
        for (idx, sym) in symbols.iter().enumerate() {
            let mut scene = rich_scene();
            scene.walls.clear();
            scene.openings.clear();
            scene.rooms.clear();
            scene.roofs.clear();
            scene.footers.clear();
            scene.rim_bands.clear();
            scene.stairs.clear();
            scene.fixtures = vec![crate::scene_ir::FixtureIR {
                id: format!("fx_{idx}"),
                level_id: "lvl_1".into(),
                symbol_type: (*sym).into(),
                category: "test".into(),
                loc_m: [0.0, 0.0, 0.0],
                rot_z_rad: 0.0,
                width_m: 1.2,
                depth_m: 0.8,
                height_m: 0.9,
                has_countertop: *sym == "dishwasher"
                    || sym.contains("cabinet")
                    || sym.contains("vanity"),
                countertop_overhang_m: 0.03,
                countertop_thickness_m: 0.038,
                countertop_material: "quartz".into(),
                has_backsplash: true,
                fill_color: None,
                countertop_color: None,
                material_overrides: std::collections::HashMap::new(),
                custom_glb_path: None,
                shower_specs: None,
            }];
            let mut state = SceneState::new();
            state.load_scene(scene).unwrap();
            let built = build_scene_mesh(&state);
            let tris = built.stats().triangle_count;
            assert!(
                tris > 12,
                "Symbol {sym} only produced {tris} triangles (placeholder box)"
            );
        }
    }

    #[test]
    fn corner_base_cabinet_countertop_is_notched_with_dual_backsplash() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures = vec![crate::scene_ir::FixtureIR {
            id: "cab_corner_1".into(),
            level_id: "lvl_1".into(),
            symbol_type: "corner_base_cabinet".into(),
            category: "kitchen_cabinet".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.9144,
            depth_m: 0.9144,
            height_m: 0.9144,
            has_countertop: true,
            countertop_overhang_m: 0.0381,
            countertop_thickness_m: 0.0381,
            countertop_material: "quartz".into(),
            has_backsplash: true,
            fill_color: None,
            countertop_color: None,
            material_overrides: std::collections::HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        }];
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let ct = built
            .parts
            .iter()
            .find(|p| p.sub_part == "CornerCountertop")
            .expect("expected CornerCountertop mesh part");

        let arm_ct = 0.6096f32 + 0.0381;
        let notch_x = -0.9144 * 0.5 + arm_ct + 0.005;
        let notch_y = 0.9144 * 0.5 - arm_ct - 0.005;
        assert!(
            ct.vertices
                .iter()
                .all(|v| !(v.pos[0] > notch_x && v.pos[1] < notch_y)),
            "countertop jutted into inside corner notch"
        );

        let has_top_wall_bs = ct
            .vertices
            .iter()
            .any(|v| v.pos[2] > 0.93 && v.pos[1] > 0.9144 * 0.5 - 0.03);
        let has_left_wall_bs = ct
            .vertices
            .iter()
            .any(|v| v.pos[2] > 0.93 && v.pos[0] < -0.9144 * 0.5 + 0.03);
        assert!(
            has_top_wall_bs,
            "missing +Y wall backsplash on corner sink/cabinet"
        );
        assert!(
            has_left_wall_bs,
            "missing -X wall backsplash on corner sink/cabinet"
        );
    }

    #[test]
    fn lighting_and_exhaust_fan_ceiling_flags_and_bounds() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        let specs = [
            (
                "fx_rec",
                "recessed_light",
                0.1524,
                0.1524,
                0.0508,
                2.3876,
                true,
            ),
            (
                "fx_wet",
                "recessed_light_wet",
                0.1524,
                0.1524,
                0.0508,
                2.3876,
                true,
            ),
            (
                "fx_ceil",
                "ceiling_light",
                0.3556,
                0.3556,
                0.1143,
                2.3241,
                true,
            ),
            (
                "fx_fan",
                "exhaust_fan",
                0.2540,
                0.2540,
                0.0635,
                2.3749,
                true,
            ),
            (
                "fx_sc",
                "wall_sconce",
                0.2540,
                0.1524,
                0.2032,
                1.7272,
                false,
            ),
        ];
        scene.fixtures = specs
            .iter()
            .map(|(id, sym, w, d, h, z, _)| crate::scene_ir::FixtureIR {
                id: (*id).into(),
                level_id: "lvl_1".into(),
                symbol_type: (*sym).into(),
                category: "lighting_ventilation".into(),
                loc_m: [0.0, 0.0, *z],
                rot_z_rad: 0.0,
                width_m: *w,
                depth_m: *d,
                height_m: *h,
                has_countertop: false,
                countertop_overhang_m: 0.0,
                countertop_thickness_m: 0.038,
                countertop_material: "quartz".into(),
                has_backsplash: false,
                fill_color: None,
                countertop_color: None,
                material_overrides: std::collections::HashMap::new(),
                custom_glb_path: None,
                shower_specs: None,
            })
            .collect();

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        for (id, _sym, _w, _d, h, z, expect_ceil) in specs {
            let entity_parts: Vec<_> = built.parts.iter().filter(|p| p.entity_id == id).collect();
            assert!(!entity_parts.is_empty(), "missing mesh parts for {id}");
            for p in entity_parts {
                assert_eq!(
                    p.is_roof_or_ceiling, expect_ceil,
                    "wrong ceiling flag on {id}"
                );
                for v in &p.vertices {
                    assert!(
                        v.pos[2] >= (z as f32) - 1e-4 && v.pos[2] <= (z + h) as f32 + 1e-4,
                        "{id} vertex z={} out of [{}, {}]",
                        v.pos[2],
                        z,
                        z + h
                    );
                }
            }
        }
    }

    #[test]
    fn electrical_and_extended_lighting_flags_and_wall_plate_alignment() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();

        let specs = [
            (
                "el_dup",
                "outlet_duplex",
                0.1524,
                0.1524,
                0.1143,
                0.4064,
                false,
                true,
            ),
            (
                "el_gfci",
                "outlet_gfci",
                0.1524,
                0.1524,
                0.1143,
                1.0668,
                false,
                true,
            ),
            (
                "el_quad",
                "outlet_quad",
                0.2032,
                0.1524,
                0.1143,
                0.4064,
                false,
                true,
            ),
            (
                "el_240",
                "outlet_240v",
                0.1778,
                0.1524,
                0.1143,
                0.4064,
                false,
                true,
            ),
            (
                "el_wp",
                "outlet_weatherproof",
                0.1524,
                0.1524,
                0.1270,
                0.4572,
                false,
                true,
            ),
            (
                "el_fl",
                "outlet_floor",
                0.1524,
                0.1524,
                0.0254,
                0.0,
                false,
                false,
            ),
            (
                "el_sw1",
                "switch_single",
                0.1524,
                0.1524,
                0.1143,
                1.2192,
                false,
                true,
            ),
            (
                "el_sw3",
                "switch_3way",
                0.1524,
                0.1524,
                0.1143,
                1.2192,
                false,
                true,
            ),
            (
                "el_swd",
                "switch_dimmer",
                0.1524,
                0.1524,
                0.1143,
                1.2192,
                false,
                true,
            ),
            (
                "el_ep",
                "electrical_panel",
                0.4064,
                0.1143,
                0.7620,
                1.0668,
                false,
                false,
            ),
            (
                "el_sub",
                "electrical_subpanel",
                0.3048,
                0.1016,
                0.5080,
                1.2192,
                false,
                false,
            ),
            (
                "el_cf",
                "ceiling_fan",
                1.3208,
                1.3208,
                0.3556,
                2.0828,
                true,
                false,
            ),
            (
                "el_pl",
                "pendant_light",
                0.3048,
                0.3048,
                0.4572,
                1.9812,
                true,
                false,
            ),
            (
                "el_ch",
                "chandelier",
                0.7112,
                0.7112,
                0.6096,
                1.8288,
                true,
                false,
            ),
            (
                "el_ext",
                "exterior_wall_light",
                0.2032,
                0.2032,
                0.3556,
                1.8288,
                false,
                false,
            ),
            (
                "el_sd",
                "smoke_detector",
                0.1524,
                0.1524,
                0.0508,
                2.3876,
                true,
                false,
            ),
        ];

        scene.fixtures = specs
            .iter()
            .map(|(id, sym, w, d, h, z, _, _)| crate::scene_ir::FixtureIR {
                id: (*id).into(),
                level_id: "lvl_1".into(),
                symbol_type: (*sym).into(),
                category: if matches!(
                    *sym,
                    "ceiling_fan"
                        | "pendant_light"
                        | "chandelier"
                        | "exterior_wall_light"
                        | "smoke_detector"
                ) {
                    "lighting_ventilation".into()
                } else {
                    "electrical".into()
                },
                loc_m: [0.0, 0.0, *z],
                rot_z_rad: 0.0,
                width_m: *w,
                depth_m: *d,
                height_m: *h,
                has_countertop: false,
                countertop_overhang_m: 0.0,
                countertop_thickness_m: 0.038,
                countertop_material: "quartz".into(),
                has_backsplash: false,
                fill_color: None,
                countertop_color: None,
                material_overrides: std::collections::HashMap::new(),
                custom_glb_path: None,
                shower_specs: None,
            })
            .collect();

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        for (id, sym, _w, d, _h, _z, expect_ceil, check_wall_plate) in specs {
            let entity_parts: Vec<_> = built.parts.iter().filter(|p| p.entity_id == id).collect();
            assert!(!entity_parts.is_empty(), "missing mesh parts for {sym}");
            let tri_count: usize = entity_parts.iter().map(|p| p.indices.len() / 3).sum();
            assert!(
                tri_count > 12,
                "{sym} produced only {tri_count} triangles (expected > 12)"
            );
            for p in &entity_parts {
                assert_eq!(
                    p.is_roof_or_ceiling, expect_ceil,
                    "wrong ceiling flag on {sym}"
                );
                if check_wall_plate {
                    for v in &p.vertices {
                        assert!(
                            v.pos[1] > 0.0 && v.pos[1] <= (d as f32) * 0.5 + 1e-4,
                            "{sym} vertex y={} not aligned to +d/2 host wall band [0, {}]",
                            v.pos[1],
                            d * 0.5
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn hvac_registers_and_controls_flags_and_wall_alignment() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();

        let specs = [
            (
                "hv_fl",
                "hvac_supply_floor",
                0.2540,
                0.1016,
                0.0254,
                0.0,
                false,
                false,
            ),
            (
                "hv_cdiff",
                "hvac_supply_ceiling",
                0.3048,
                0.3048,
                0.0508,
                2.3876,
                true,
                false,
            ),
            (
                "hv_wsup",
                "hvac_supply_wall",
                0.3048,
                0.1016,
                0.1524,
                2.0320,
                false,
                true,
            ),
            (
                "hv_wret",
                "hvac_return_wall",
                0.5080,
                0.1016,
                0.3556,
                0.3048,
                false,
                true,
            ),
            (
                "hv_cret",
                "hvac_return_ceiling",
                0.5080,
                0.5080,
                0.0508,
                2.3876,
                true,
                false,
            ),
            (
                "hv_stat",
                "thermostat_wall",
                0.1524,
                0.1524,
                0.1143,
                1.5240,
                false,
                true,
            ),
            (
                "hv_mini",
                "mini_split_indoor",
                0.8636,
                0.2286,
                0.3048,
                2.0320,
                false,
                false,
            ),
        ];

        scene.fixtures = specs
            .iter()
            .map(|(id, sym, w, d, h, z, _, _)| crate::scene_ir::FixtureIR {
                id: (*id).into(),
                level_id: "lvl_1".into(),
                symbol_type: (*sym).into(),
                category: "mechanical_utility".into(),
                loc_m: [0.0, 0.0, *z],
                rot_z_rad: 0.0,
                width_m: *w,
                depth_m: *d,
                height_m: *h,
                has_countertop: false,
                countertop_overhang_m: 0.0,
                countertop_thickness_m: 0.038,
                countertop_material: "quartz".into(),
                has_backsplash: false,
                fill_color: None,
                countertop_color: None,
                material_overrides: std::collections::HashMap::new(),
                custom_glb_path: None,
                shower_specs: None,
            })
            .collect();

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        for (id, sym, _w, d, _h, _z, expect_ceil, check_wall_plate) in specs {
            let entity_parts: Vec<_> = built.parts.iter().filter(|p| p.entity_id == id).collect();
            assert!(!entity_parts.is_empty(), "missing mesh parts for {sym}");
            let tri_count: usize = entity_parts.iter().map(|p| p.indices.len() / 3).sum();
            assert!(
                tri_count > 12,
                "{sym} produced only {tri_count} triangles (expected > 12)"
            );
            for p in &entity_parts {
                assert_eq!(
                    p.is_roof_or_ceiling, expect_ceil,
                    "wrong ceiling flag on {sym}"
                );
                if check_wall_plate {
                    for v in &p.vertices {
                        assert!(
                            v.pos[1] > 0.0 && v.pos[1] <= (d as f32) * 0.5 + 1e-4,
                            "{sym} vertex y={} not aligned to +d/2 host wall band [0, {}]",
                            v.pos[1],
                            d * 0.5
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn concrete_floor_uses_concrete_material_style_not_shingle_or_stone() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();
        scene.rooms[0].floor_pattern = "concrete_stipple".into();

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let floor_part = built
            .parts
            .iter()
            .find(|p| p.sub_part == "Floor")
            .expect("expected Floor part");
        assert_eq!(
            floor_part.material.style,
            crate::mesh::MaterialStyle::Concrete
        );
    }

    #[test]
    fn u_shaped_stair_upper_flight_aligns_with_railing_bounds() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.fixtures.clear();

        scene.stairs = vec![StairIR {
            id: "stair_u_left".into(),
            level_id: "lvl_1".into(),
            stair_type: "u-shaped".into(),
            loc_m: [-0.813, -3.048, 0.0],
            rot_z_rad: -std::f64::consts::FRAC_PI_2,
            width_m: 0.9144,
            total_rise_m: 2.6924,
            num_steps: 14,
            tread_depth_m: 0.254,
            total_run_m: 3.048,
            turn_direction: "left".into(),
            landing_depth_m: 0.9652,
            steps_before_landing: 7,
            winder_count: 0,
            inner_radius_m: 0.0508,
            rotation_degrees: 270.0,
            has_left_rail: true,
            has_right_rail: true,
            rail_height_m: 0.9144,
            railing_paths_m: vec![vec![
                [-0.813, -3.048, 0.0],
                [0.711, -3.048, 1.3462],
                [0.711, -2.9972, 1.3462],
                [-0.813, -2.9972, 2.6924],
            ]],
        }];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let treads = built
            .parts
            .iter()
            .find(|p| p.sub_part == "Treads")
            .expect("expected Treads part");
        let upper_verts: Vec<_> = treads.vertices.iter().filter(|v| v.pos[2] > 1.40).collect();
        assert!(
            !upper_verts.is_empty(),
            "expected upper flight tread geometry"
        );
        for v in upper_verts {
            assert!(
                v.pos[0] >= -0.85 && v.pos[0] <= 0.74,
                "upper tread X={} outside railing bounds",
                v.pos[0]
            );
            assert!(
                v.pos[1] >= -3.03 && v.pos[1] <= -2.06,
                "upper tread Y={} outside left-turn U-stair railing bounds",
                v.pos[1]
            );
        }

        // Verify right-turn symmetry moves upper flight to +Y side
        let mut right_scene = rich_scene();
        right_scene.walls.clear();
        right_scene.openings.clear();
        right_scene.rooms.clear();
        right_scene.roofs.clear();
        right_scene.footers.clear();
        right_scene.rim_bands.clear();
        right_scene.fixtures.clear();
        right_scene.stairs = vec![StairIR {
            id: "stair_u_right".into(),
            level_id: "lvl_1".into(),
            stair_type: "u-shaped".into(),
            loc_m: [0.0, 0.0, 0.0],
            rot_z_rad: 0.0,
            width_m: 0.9144,
            total_rise_m: 2.6924,
            num_steps: 14,
            tread_depth_m: 0.254,
            total_run_m: 3.048,
            turn_direction: "right".into(),
            landing_depth_m: 0.9652,
            steps_before_landing: 7,
            winder_count: 0,
            inner_radius_m: 0.0508,
            rotation_degrees: 270.0,
            has_left_rail: false,
            has_right_rail: false,
            rail_height_m: 0.9144,
            railing_paths_m: vec![],
        }];
        let mut right_state = SceneState::new();
        right_state.load_scene(right_scene).unwrap();
        let right_built = build_scene_mesh(&right_state);
        let right_treads = right_built
            .parts
            .iter()
            .find(|p| p.sub_part == "Treads")
            .unwrap();
        assert!(
            right_treads
                .vertices
                .iter()
                .filter(|v| v.pos[2] > 1.40)
                .all(|v| v.pos[0] >= 0.94 && v.pos[0] <= 1.90),
            "right-turn U-stair upper flight X bounds misaligned"
        );
    }

    #[test]
    fn stair_cutout_flush_against_room_wall_is_clipped_not_dropped() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();

        // 4m x 4m room with a 1m x 1.2m cutout overhanging the y=2.0 wall edge by 0.2m
        scene.rooms[0].outer_m = vec![[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]];
        scene.rooms[0].floor_holes_m = vec![vec![[-0.5, 1.0], [0.5, 1.0], [0.5, 2.2], [-0.5, 2.2]]];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let floor_part = built
            .parts
            .iter()
            .find(|p| p.sub_part == "Floor")
            .expect("expected Floor part");
        let top_z = floor_part.z_max_m;
        let mut top_area = 0.0f32;
        for &tri in floor_part.indices.as_chunks::<3>().0 {
            let a = floor_part.vertices[tri[0] as usize].pos;
            let b = floor_part.vertices[tri[1] as usize].pos;
            let c = floor_part.vertices[tri[2] as usize].pos;
            if (a[2] - top_z).abs() < 1e-4
                && (b[2] - top_z).abs() < 1e-4
                && (c[2] - top_z).abs() < 1e-4
            {
                let abx = b[0] - a[0];
                let aby = b[1] - a[1];
                let acx = c[0] - a[0];
                let acy = c[1] - a[1];
                top_area += 0.5 * (abx * acy - aby * acx).abs();
            }
        }
        // Expected area = 16.0 - 1.0 * 1.0 = 15.0 m^2
        assert!(
            (top_area - 15.0).abs() < 0.05,
            "expected clipped cutout floor area ~15.0 m^2, got {top_area}"
        );
    }

    fn bare_fixture_scene(fx: crate::scene_ir::FixtureIR) -> SceneState {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures = vec![fx];
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        state
    }

    fn test_fixture(
        id: &str,
        sym: &str,
        z: f64,
        w: f64,
        d: f64,
        h: f64,
        ct: bool,
    ) -> crate::scene_ir::FixtureIR {
        crate::scene_ir::FixtureIR {
            id: id.into(),
            level_id: "lvl_1".into(),
            symbol_type: sym.into(),
            category: "kitchen_cabinet".into(),
            loc_m: [0.0, 0.0, z],
            rot_z_rad: 0.0,
            width_m: w,
            depth_m: d,
            height_m: h,
            has_countertop: ct,
            countertop_overhang_m: 0.0381,
            countertop_thickness_m: 0.0381,
            countertop_material: "quartz".into(),
            has_backsplash: true,
            fill_color: None,
            countertop_color: None,
            material_overrides: std::collections::HashMap::new(),
            custom_glb_path: None,
            shower_specs: None,
        }
    }

    #[test]
    fn sink_base_cabinet_has_countertop_cutout_and_deep_bowl() {
        let state = bare_fixture_scene(test_fixture(
            "sink_1",
            "sink_base_cabinet",
            0.0,
            0.762,
            0.6096,
            0.9144,
            true,
        ));
        let built = build_scene_mesh(&state);
        let top = 0.9144f32;
        let ct = built
            .parts
            .iter()
            .find(|p| p.sub_part == "RunCountertop")
            .expect("countertop");
        // No countertop top-face triangle may cover the sink opening center (0, -0.02).
        for tri in ct.indices.as_chunks::<3>().0 {
            let v: Vec<[f32; 3]> = tri.iter().map(|&i| ct.vertices[i as usize].pos).collect();
            if v.iter().all(|p| (p[2] - top).abs() < 1e-4) {
                let cx = (v[0][0] + v[1][0] + v[2][0]) / 3.0;
                let cy = (v[0][1] + v[1][1] + v[2][1]) / 3.0;
                assert!(
                    !(cx.abs() < 0.2 && (cy + 0.02).abs() < 0.12),
                    "countertop still covers the sink opening at ({cx}, {cy})"
                );
            }
        }
        let basin = built
            .parts
            .iter()
            .find(|p| p.sub_part == "Basin")
            .expect("basin");
        let min_z = basin
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::INFINITY, f32::min);
        assert!(min_z < top - 0.15, "bowl too shallow: floor at z={min_z}");
    }

    #[test]
    fn kitchen_sink_fixture_hangs_below_counter_instead_of_raised_block() {
        let state = bare_fixture_scene(test_fixture(
            "ks_1",
            "kitchen_sink_double",
            0.876,
            0.838,
            0.559,
            0.229,
            false,
        ));
        let built = build_scene_mesh(&state);
        let bowl = built
            .parts
            .iter()
            .find(|p| p.entity_id == "ks_1" && p.sub_part == "Body")
            .or_else(|| built.parts.iter().find(|p| p.entity_id == "ks_1"))
            .expect("kitchen sink part");
        let min_z = bowl
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::INFINITY, f32::min);
        let max_z = bowl
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!(
            min_z < 0.876 - 0.15,
            "bowl should extend below the counter, min z={min_z}"
        );
        assert!(
            max_z < 0.876 + 0.02,
            "sink must not be a raised block, max z={max_z}"
        );
    }

    #[test]
    fn test_cathedral_ceiling_facets_mesh() {
        let scene = SceneIR {
            schema_version: crate::scene_ir::SCENE_IR_SCHEMA_VERSION,
            plan_center_in: [0.0, 0.0],
            sun: SunIR::default(),
            levels: vec![LevelIR {
                id: "lvl_1".into(),
                name: "Level 1".into(),
                elevation_m: 0.0,
                height_m: 2.4384,
                floor_thickness_m: 0.254,
            }],
            walls: vec![],
            openings: vec![],
            rooms: vec![RoomIR {
                id: "room_cathedral".into(),
                level_id: "lvl_1".into(),
                name: "Great Room".into(),
                outer_m: vec![[-3.0, -4.0], [3.0, -4.0], [3.0, 4.0], [-3.0, 4.0]],
                floor_outer_m: vec![],
                floor_holes_m: vec![],
                ceiling_holes_m: vec![],
                ceiling_facets_m: vec![
                    vec![
                        [-3.0, 0.0, 5.0],
                        [3.0, 0.0, 5.0],
                        [3.0, 4.0, 2.4384],
                        [-3.0, 4.0, 2.4384],
                    ],
                    vec![
                        [-3.0, -4.0, 2.4384],
                        [3.0, -4.0, 2.4384],
                        [3.0, 0.0, 5.0],
                        [-3.0, 0.0, 5.0],
                    ],
                ],
                z_top_m: 0.0,
                thickness_m: 0.254,
                ceiling_z_m: 2.4384,
                floor_pattern: "none".into(),
                pattern_rotation_deg: 0.0,
                pattern_scale: 1.0,
                ceiling_pattern: String::new(),
                ceiling_pattern_rotation_deg: 0.0,
                ceiling_pattern_scale: 1.0,
                ceiling_color: None,
                guardrail_paths_m: vec![],
                guardrail_height_m: 0.9144,
                ceiling_slab_top_m: 0.0,
                ceiling_tray_inner_m: vec![],
                ceiling_gable_walls_m: vec![],
            }],
            roofs: vec![],
            footers: vec![],
            rim_bands: vec![],
            stairs: vec![],
            fixtures: vec![],
            columns: vec![],
            beams: vec![],
            railings: vec![],
            custom_assets: vec![],
            framing_members: vec![],
        };
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let ceil = built
            .parts
            .iter()
            .find(|p| p.entity_id == "room_cathedral" && p.sub_part == "Ceiling")
            .expect("cathedral ceiling part");
        assert!(!ceil.indices.is_empty());
        let min_z = ceil
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::INFINITY, f32::min);
        let max_z = ceil
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!(
            min_z < 2.4384 && min_z > 2.35,
            "unexpected min ceiling z: {min_z}"
        );
        assert!(
            max_z < 5.0 && max_z > 4.98,
            "expected ceiling tucked just below 5.0m ridge: {max_z}"
        );
    }

    #[test]
    fn upper_level_gable_infill_hidden_when_level_1_isolated() {
        let scene = SceneIR {
            schema_version: crate::scene_ir::SCENE_IR_SCHEMA_VERSION,
            plan_center_in: [0.0, 0.0],
            sun: SunIR::default(),
            levels: vec![
                LevelIR {
                    id: "lvl_1".into(),
                    name: "Level 1".into(),
                    elevation_m: 0.0,
                    height_m: 2.4384,
                    floor_thickness_m: 0.254,
                },
                LevelIR {
                    id: "lvl_2".into(),
                    name: "Level 2".into(),
                    elevation_m: 2.6924,
                    height_m: 2.4384,
                    floor_thickness_m: 0.254,
                },
            ],
            walls: vec![],
            openings: vec![],
            rooms: vec![],
            roofs: vec![RoofIR {
                id: "roof_l2".into(),
                level_id: "lvl_2".into(),
                material: "asphalt_shingle".into(),
                thickness_m: 0.20,
                facets: vec![],
                gable_infills: vec![GableInfillIR {
                    p_start_m: [-3.0, -2.0],
                    p_end_m: [-3.0, 2.0],
                    p_peak_m: [-3.0, 0.0],
                    z_base_m: 5.1308,
                    z_end_m: None,
                    z_peak_m: 6.9596,
                    thickness_m: 0.14,
                    finish: "Drywall".into(),
                    level_id: "lvl_2".into(),
                    color: None,
                    left_finish: String::new(),
                    right_finish: String::new(),
                    left_color: None,
                    right_color: None,
                }],
            }],
            footers: vec![],
            rim_bands: vec![],
            stairs: vec![],
            fixtures: vec![],
            columns: vec![],
            beams: vec![],
            railings: vec![],
            custom_assets: vec![],
            framing_members: vec![],
        };
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let infill = built
            .parts
            .iter()
            .find(|p| p.entity_id == "roof_l2" && p.sub_part == "GableInfill")
            .expect("Level 2 gable infill part");
        assert_eq!(infill.level_id, "lvl_2");
        let filter = crate::picking::PickFilter {
            hide_roofs: false,
            dollhouse_level_id: Some("lvl_1".into()),
            level_cutoff_z_m: Some(2.4384),
            section_plane: None,
        };
        assert!(!crate::picking::is_part_visible(
            &infill.level_id,
            infill.is_roof_or_ceiling,
            infill.z_min_m,
            infill.z_max_m,
            &filter,
        ));
    }

    #[test]
    fn winder_stair_emits_wedges_and_aligns_upper_flight() {
        for turn in ["left", "right"] {
            let mut scene = rich_scene();
            scene.rooms.clear();
            scene.roofs.clear();
            scene.footers.clear();
            scene.rim_bands.clear();
            scene.walls.clear();
            scene.openings.clear();
            scene.fixtures.clear();

            let w: f32 = 0.9144;
            let td: f32 = 0.2667;
            let rise: f32 = 2.6924;
            scene.stairs = vec![StairIR {
                id: format!("winder_{turn}"),
                level_id: "lvl_1".into(),
                stair_type: "l-shaped".into(),
                loc_m: [0.0, 0.0, 0.0],
                rot_z_rad: 0.0,
                width_m: w as f64,
                total_rise_m: rise as f64,
                num_steps: 14,
                tread_depth_m: td as f64,
                total_run_m: 11.0 * (td as f64),
                turn_direction: turn.into(),
                landing_depth_m: w as f64,
                steps_before_landing: 6,
                winder_count: 3,
                inner_radius_m: 0.15,
                rotation_degrees: 270.0,
                has_left_rail: true,
                has_right_rail: true,
                rail_height_m: 0.9144,
                railing_paths_m: vec![],
            }];

            let mut state = SceneState::new();
            state.load_scene(scene).unwrap();
            let built = build_scene_mesh(&state);
            let treads = built
                .parts
                .iter()
                .find(|p| p.entity_kind == "stair" && p.sub_part == "Treads")
                .expect("winder stair treads");

            let riser = rise / 14.0;
            let rb = 6.0 * td;
            // Verify winder vertices exist inside the turn square across steps 6..9.
            let winder_verts: Vec<_> = treads
                .vertices
                .iter()
                .filter(|v| {
                    v.pos[0] >= -0.01
                        && v.pos[0] <= w + 0.01
                        && v.pos[1] >= rb - 0.01
                        && v.pos[1] <= rb + w + 0.01
                        && v.pos[2] > 6.0 * riser + 0.02
                        && v.pos[2] < 9.0 * riser + 0.02
                })
                .collect();
            assert!(
                winder_verts.len() >= 6,
                "expected winder wedge geometry in turn square for {turn}"
            );

            // Verify Flight 2 (above z_after = 9 * riser) extends the exact full 5-tread upper run.
            let upper_verts: Vec<_> = treads
                .vertices
                .iter()
                .filter(|v| v.pos[2] > 9.0 * riser + 0.02)
                .collect();
            assert!(!upper_verts.is_empty());
            let min_x = upper_verts
                .iter()
                .map(|v| v.pos[0])
                .fold(f32::INFINITY, f32::min);
            let max_x = upper_verts
                .iter()
                .map(|v| v.pos[0])
                .fold(f32::NEG_INFINITY, f32::max);
            if turn == "left" {
                assert!((min_x - (-5.0 * td)).abs() < 0.02, "min_x={min_x}");
                assert!((max_x - 0.0).abs() < 0.02, "max_x={max_x}");
            } else {
                assert!((min_x - w).abs() < 0.02, "min_x={min_x}");
                assert!((max_x - (w + 5.0 * td)).abs() < 0.02, "max_x={max_x}");
            }
        }
    }

    #[test]
    fn spiral_stair_sweeps_same_direction_as_railings_and_has_center_pole() {
        for turn in ["left", "right"] {
            let mut scene = rich_scene();
            scene.rooms.clear();
            scene.roofs.clear();
            scene.footers.clear();
            scene.rim_bands.clear();
            scene.walls.clear();
            scene.openings.clear();
            scene.fixtures.clear();

            let inner_r = 0.1524_f64;
            let w = 0.9144_f64;
            let outer_r = inner_r + w;
            let rot_deg = 270.0_f64;
            let rot_rad = rot_deg.to_radians();
            // Simulate SceneIR transform for ang=0 (EstiSketch +X): rot_z = -PI/2, base_ang = 0.
            let dir_y_up = if turn == "left" { 1.0 } else { -1.0 };
            let rail_path: Vec<[f64; 3]> = (0..=18)
                .map(|i| {
                    let frac = (i as f64) / 18.0;
                    let theta = frac * rot_rad * dir_y_up;
                    [outer_r * theta.cos(), outer_r * theta.sin(), frac * 2.6924]
                })
                .collect();

            scene.stairs = vec![StairIR {
                id: format!("spiral_{turn}"),
                level_id: "lvl_1".into(),
                stair_type: "spiral".into(),
                loc_m: [0.0, 0.0, 0.0],
                rot_z_rad: -std::f64::consts::FRAC_PI_2,
                width_m: w,
                total_rise_m: 2.6924,
                num_steps: 14,
                tread_depth_m: 0.25,
                total_run_m: 3.0,
                turn_direction: turn.into(),
                landing_depth_m: w,
                steps_before_landing: 7,
                winder_count: 0,
                inner_radius_m: inner_r,
                rotation_degrees: rot_deg,
                has_left_rail: true,
                has_right_rail: true,
                rail_height_m: 0.9144,
                railing_paths_m: vec![rail_path],
            }];

            let mut state = SceneState::new();
            state.load_scene(scene).unwrap();
            let built = build_scene_mesh(&state);
            let treads = built
                .parts
                .iter()
                .find(|p| p.entity_kind == "stair" && p.sub_part == "Treads")
                .expect("spiral treads");

            // Center pole should extend above top step (2.6924 + 0.9144 = 3.6068 m).
            assert!(treads.z_max_m > 3.55, "pole top={}", treads.z_max_m);

            // Lowest step vertices (near z = 2.6924 / 14 = 0.192 m) must lie in the first
            // sweep octant matching `dir_y_up`, not opposite!
            let riser = 2.6924_f32 / 14.0;
            let first_step_verts: Vec<_> = treads
                .vertices
                .iter()
                .filter(|v| {
                    let r = (v.pos[0] * v.pos[0] + v.pos[1] * v.pos[1]).sqrt();
                    r > (inner_r as f32) + 0.15 && v.pos[2] > riser * 0.5 && v.pos[2] < riser * 1.15
                })
                .collect();
            assert!(!first_step_verts.is_empty());
            let avg_y: f32 = first_step_verts.iter().map(|v| v.pos[1]).sum::<f32>()
                / (first_step_verts.len() as f32);
            if turn == "left" {
                assert!(
                    avg_y > 0.05,
                    "left turn step should sweep +Y in 3D, got {avg_y}"
                );
            } else {
                assert!(
                    avg_y < -0.05,
                    "right turn step should sweep -Y in 3D, got {avg_y}"
                );
            }
        }
    }

    #[test]
    fn room_guardrail_paths_emit_guardrail_part_on_room_level() {
        let mut scene = rich_scene();
        scene.rooms[0].level_id = "lvl_2".into();
        scene.rooms[0].z_top_m = 2.6924;
        scene.rooms[0].guardrail_paths_m = vec![
            vec![[0.0, 0.0, 2.6924], [1.0, 0.0, 2.6924]],
            vec![[1.0, 0.0, 2.6924], [1.0, 1.0, 2.6924]],
        ];
        scene.rooms[0].guardrail_height_m = 0.9144;
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);
        let guard = built
            .parts
            .iter()
            .find(|p| p.entity_kind == "room" && p.sub_part == "Guardrail")
            .expect("room guardrail part");
        assert_eq!(guard.level_id, "lvl_2");
        assert!(!guard.is_roof_or_ceiling);
        assert!(guard.z_min_m >= 2.68 && guard.z_max_m >= 3.58);

        let filter_l1 = crate::picking::PickFilter {
            hide_roofs: false,
            dollhouse_level_id: Some("lvl_1".into()),
            level_cutoff_z_m: Some(2.4384),
            section_plane: None,
        };
        assert!(!crate::picking::is_part_visible(
            &guard.level_id,
            guard.is_roof_or_ceiling,
            guard.z_min_m,
            guard.z_max_m,
            &filter_l1,
        ));
    }

    #[test]
    fn gable_infill_inherits_wall_side_finishes_and_colors() {
        let mut scene = rich_scene();
        scene.roofs[0].gable_infills = vec![GableInfillIR {
            p_start_m: [-3.0, -2.0],
            p_end_m: [-3.0, 2.0],
            p_peak_m: [-3.0, 0.0],
            z_base_m: 2.4384,
            z_end_m: None,
            z_peak_m: 3.6,
            thickness_m: 0.14,
            finish: "Hardie Lap Siding".into(),
            level_id: "lvl_1".into(),
            color: Some([0.45, 0.65, 0.88]),
            left_finish: "Drywall".into(),
            right_finish: "Hardie Lap Siding".into(),
            left_color: None,
            right_color: Some([0.45, 0.65, 0.88]),
        }];
        scene.rim_bands[0].finish = "Hardie Lap Siding".into();
        scene.rim_bands[0].color = Some([0.45, 0.65, 0.88]);

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let infills: Vec<&MeshPart> = built
            .parts
            .iter()
            .filter(|p| p.entity_kind == "roof" && p.sub_part == "GableInfill")
            .collect();
        let siding_infill = infills
            .iter()
            .find(|p| p.material.name == "Hardie Lap Siding")
            .expect("siding gable infill part");
        assert!((siding_infill.material.base_color[0] - 0.45).abs() < 1e-4);
        assert!((siding_infill.material.base_color[1] - 0.65).abs() < 1e-4);
        assert!((siding_infill.material.base_color[2] - 0.88).abs() < 1e-4);

        let drywall_infill = infills
            .iter()
            .find(|p| p.material.name == "Drywall")
            .expect("interior drywall gable infill face");
        assert!((drywall_infill.material.base_color[0] - 0.91).abs() < 1e-2);

        let rim = built
            .parts
            .iter()
            .find(|p| p.entity_kind == "rim_band" && p.sub_part == "RimBand")
            .expect("rim band part");
        assert_eq!(rim.material.name, "Hardie Lap Siding");
        assert!((rim.material.base_color[0] - 0.45).abs() < 1e-4);
        assert!((rim.material.base_color[2] - 0.88).abs() < 1e-4);
    }

    #[test]
    fn emits_square_rectangular_and_round_columns_with_optional_trim() {
        let mut scene = rich_scene();
        scene.columns = vec![
            ColumnIR {
                id: "col_sq".into(),
                level_id: "lvl_1".into(),
                shape: "square".into(),
                loc_m: [-1.0, 0.0, 0.0],
                rot_z_rad: 0.0,
                width_m: 0.14,
                depth_m: 0.14,
                height_m: 2.4384,
                material: "wood".into(),
                color: None,
                has_base_trim: true,
                has_capital: true,
            },
            ColumnIR {
                id: "col_rect".into(),
                level_id: "lvl_1".into(),
                shape: "rectangular".into(),
                loc_m: [0.0, 0.0, 0.0],
                rot_z_rad: 0.25,
                width_m: 0.25,
                depth_m: 0.15,
                height_m: 2.4384,
                material: "steel".into(),
                color: None,
                has_base_trim: false,
                has_capital: false,
            },
            ColumnIR {
                id: "col_rnd".into(),
                level_id: "lvl_1".into(),
                shape: "round".into(),
                loc_m: [1.0, 0.0, 0.0],
                rot_z_rad: 0.0,
                width_m: 0.20,
                depth_m: 0.20,
                height_m: 2.4384,
                material: "painted_wood".into(),
                color: Some([0.95, 0.95, 0.95]),
                has_base_trim: true,
                has_capital: true,
            },
        ];

        let mut state = SceneState::new();
        let summary = state.load_scene(scene).unwrap();
        assert_eq!(summary.column_count, 3);
        let built = build_scene_mesh(&state);

        assert!(built.parts.iter().any(|p| p.entity_id == "col_sq"
            && p.entity_kind == "column"
            && p.sub_part == "Shaft"));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_id == "col_sq" && p.sub_part == "BaseTrim"));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_id == "col_sq" && p.sub_part == "Capital"));
        let steel_shaft = built
            .parts
            .iter()
            .find(|p| p.entity_id == "col_rect" && p.sub_part == "Shaft")
            .expect("rectangular steel shaft");
        assert!((steel_shaft.material.metallic - 0.85).abs() < 1e-3);
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_id == "col_rnd" && p.sub_part == "Shaft"));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_id == "col_rnd" && p.sub_part == "BaseTrim"));

        let picker = crate::picking::ScenePicker::from_mesh(&built);
        let hit = picker.pick_ray(
            Vec3::new(1.0, -0.8, 1.2),
            Vec3::new(0.0, 1.0, 0.0),
            &crate::picking::PickFilter::default(),
        );
        let hit = hit.expect("should hit round column");
        assert_eq!(hit.entity_id, "col_rnd");
        assert_eq!(hit.entity_kind, "column");
    }

    #[test]
    fn emits_rectangular_cantilever_and_steel_i_beams() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();
        scene.beams = vec![
            BeamIR {
                id: "beam_cant".into(),
                level_id: "lvl_1".into(),
                start_m: [-1.0, 0.0],
                end_m: [1.0, 0.0],
                width_m: 0.14,
                depth_m: 0.28575,
                elevation_m: 2.15,
                beam_type: "cantilever".into(),
                material: "lvl".into(),
                profile: "rectangular".into(),
                cantilever_start_m: 0.25,
                cantilever_end_m: 0.50,
                color: None,
            },
            BeamIR {
                id: "beam_steel".into(),
                level_id: "lvl_1".into(),
                start_m: [-1.5, 1.5],
                end_m: [1.5, 1.5],
                width_m: 0.16,
                depth_m: 0.30,
                elevation_m: 2.10,
                beam_type: "load_bearing".into(),
                material: "steel".into(),
                profile: "i_beam".into(),
                cantilever_start_m: 0.0,
                cantilever_end_m: 0.0,
                color: None,
            },
        ];

        let mut state = SceneState::new();
        let summary = state.load_scene(scene).unwrap();
        assert_eq!(summary.beam_count, 2);
        let built = build_scene_mesh(&state);

        let cant_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "beam_cant" && p.sub_part == "Body")
            .expect("cantilever beam part");
        assert_eq!(cant_part.entity_kind, "beam");
        let min_x = cant_part
            .vertices
            .iter()
            .map(|v| v.pos[0])
            .fold(f32::INFINITY, f32::min);
        let max_x = cant_part
            .vertices
            .iter()
            .map(|v| v.pos[0])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!((min_x - (-1.25)).abs() < 1e-3, "min_x={min_x}");
        assert!((max_x - 1.50).abs() < 1e-3, "max_x={max_x}");

        let steel_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "beam_steel" && p.sub_part == "Body")
            .expect("steel I-beam part");
        assert!((steel_part.material.metallic - 0.85).abs() < 1e-3);
        assert!(steel_part.indices.len() / 3 >= 36);

        let picker = crate::picking::ScenePicker::from_mesh(&built);
        let hit = picker
            .pick_ray(
                Vec3::new(0.0, 0.0, 1.5),
                Vec3::new(0.0, 0.0, 1.0),
                &crate::picking::PickFilter::default(),
            )
            .expect("should hit beam_cant from below");
        assert_eq!(hit.entity_id, "beam_cant");
        assert_eq!(hit.entity_kind, "beam");
    }

    #[test]
    fn emits_dropped_tray_and_vaulted_room_ceilings() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();
        scene.columns.clear();
        scene.beams.clear();
        scene.rooms = vec![
            RoomIR {
                id: "rm_dropped".into(),
                level_id: "lvl_1".into(),
                name: "Dropped".into(),
                outer_m: vec![[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]],
                floor_outer_m: vec![],
                floor_holes_m: vec![],
                ceiling_holes_m: vec![],
                ceiling_facets_m: vec![],
                z_top_m: 0.0,
                thickness_m: 0.254,
                ceiling_z_m: 2.1336,
                floor_pattern: "none".into(),
                pattern_rotation_deg: 0.0,
                pattern_scale: 1.0,
                ceiling_pattern: String::new(),
                ceiling_pattern_rotation_deg: 0.0,
                ceiling_pattern_scale: 1.0,
                ceiling_color: None,
                guardrail_paths_m: vec![],
                guardrail_height_m: 0.9144,
                ceiling_slab_top_m: 2.4384,
                ceiling_tray_inner_m: vec![],
                ceiling_gable_walls_m: vec![],
            },
            RoomIR {
                id: "rm_tray".into(),
                level_id: "lvl_1".into(),
                name: "Tray".into(),
                outer_m: vec![[3.0, -2.0], [7.0, -2.0], [7.0, 2.0], [3.0, 2.0]],
                floor_outer_m: vec![],
                floor_holes_m: vec![],
                ceiling_holes_m: vec![],
                ceiling_facets_m: vec![],
                z_top_m: 0.0,
                thickness_m: 0.254,
                ceiling_z_m: 2.1336,
                floor_pattern: "none".into(),
                pattern_rotation_deg: 0.0,
                pattern_scale: 1.0,
                ceiling_pattern: String::new(),
                ceiling_pattern_rotation_deg: 0.0,
                ceiling_pattern_scale: 1.0,
                ceiling_color: None,
                guardrail_paths_m: vec![],
                guardrail_height_m: 0.9144,
                ceiling_slab_top_m: 2.4384,
                ceiling_tray_inner_m: vec![[3.6, -1.4], [6.4, -1.4], [6.4, 1.4], [3.6, 1.4]],
                ceiling_gable_walls_m: vec![],
            },
            RoomIR {
                id: "rm_vault".into(),
                level_id: "lvl_1".into(),
                name: "Vault".into(),
                outer_m: vec![[-7.0, -2.0], [-3.0, -2.0], [-3.0, 2.0], [-7.0, 2.0]],
                floor_outer_m: vec![],
                floor_holes_m: vec![],
                ceiling_holes_m: vec![],
                ceiling_facets_m: vec![
                    vec![
                        [-7.0, -2.0, 2.4384],
                        [-3.0, -2.0, 2.4384],
                        [-3.0, 0.0, 3.1],
                        [-7.0, 0.0, 3.1],
                    ],
                    vec![
                        [-7.0, 0.0, 3.1],
                        [-3.0, 0.0, 3.1],
                        [-3.0, 2.0, 2.4384],
                        [-7.0, 2.0, 2.4384],
                    ],
                ],
                z_top_m: 0.0,
                thickness_m: 0.254,
                ceiling_z_m: 2.4384,
                floor_pattern: "none".into(),
                pattern_rotation_deg: 0.0,
                pattern_scale: 1.0,
                ceiling_pattern: String::new(),
                ceiling_pattern_rotation_deg: 0.0,
                ceiling_pattern_scale: 1.0,
                ceiling_color: None,
                guardrail_paths_m: vec![],
                guardrail_height_m: 0.9144,
                ceiling_slab_top_m: 0.0,
                ceiling_tray_inner_m: vec![],
                ceiling_gable_walls_m: vec![
                    vec![[-7.0, -2.0, 2.4384], [-7.0, 2.0, 2.4384], [-7.0, 0.0, 3.1]],
                    vec![[-3.0, -2.0, 2.4384], [-3.0, 2.0, 2.4384], [-3.0, 0.0, 3.1]],
                ],
            },
        ];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let drop_ceil = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rm_dropped" && p.sub_part == "Ceiling")
            .expect("dropped ceiling");
        let drop_min_z = drop_ceil
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::INFINITY, f32::min);
        let drop_max_z = drop_ceil
            .vertices
            .iter()
            .map(|v| v.pos[2])
            .fold(f32::NEG_INFINITY, f32::max);
        assert!((drop_min_z - 2.1336).abs() < 1e-3);
        assert!((drop_max_z - (2.4384 + 0.05)).abs() < 1e-3);

        let tray_ceil = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rm_tray" && p.sub_part == "Ceiling")
            .expect("tray ceiling");
        assert!(tray_ceil
            .vertices
            .iter()
            .any(|v| (v.pos[2] - 2.1336).abs() < 1e-3));
        assert!(tray_ceil
            .vertices
            .iter()
            .any(|v| (v.pos[2] - 2.4384).abs() < 1e-3));

        let vault_ceil = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rm_vault" && p.sub_part == "Ceiling")
            .expect("vault ceiling");
        assert!(vault_ceil.indices.len() >= 18);
    }

    #[test]
    fn emits_all_five_standalone_railing_styles() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();
        scene.columns.clear();
        scene.beams.clear();

        let styles = [
            ("r_bal", "baluster", "wood"),
            ("r_cab", "cable", "metal"),
            ("r_gls", "glass", "aluminum"),
            ("r_slt", "horizontal_slat", "cedar"),
            ("r_sld", "solid_half_wall", "painted_wood"),
        ];
        scene.railings = styles
            .iter()
            .enumerate()
            .map(|(i, (id, style, mat))| RailingIR {
                id: (*id).into(),
                level_id: "lvl_1".into(),
                start_m: [-1.5, (i as f64) * 1.2],
                end_m: [1.5, (i as f64) * 1.2],
                height_m: 0.9144,
                elevation_m: 0.0,
                rail_width_m: 0.0889,
                post_size_m: 0.0889,
                post_spacing_m: 1.8288,
                baluster_spacing_m: 0.1016,
                bottom_clearance_m: 0.0889,
                style: (*style).into(),
                material: (*mat).into(),
                include_start_post: true,
                include_end_post: true,
                color: None,
            })
            .collect();

        let mut state = SceneState::new();
        let summary = state.load_scene(scene).unwrap();
        assert_eq!(summary.railing_count, 5);
        let built = build_scene_mesh(&state);

        for (id, _style, _mat) in styles {
            let body = built
                .parts
                .iter()
                .find(|p| p.entity_id == id && p.sub_part == "Body")
                .expect("railing body part");
            assert_eq!(body.entity_kind, "railing");
            assert!(!body.indices.is_empty());
        }

        let cables = built
            .parts
            .iter()
            .find(|p| p.entity_id == "r_cab" && p.sub_part == "Cables")
            .expect("cable sub-part");
        assert!(cables.material.metallic >= 0.85);

        let glass = built
            .parts
            .iter()
            .find(|p| p.entity_id == "r_gls" && p.sub_part == "Glass")
            .expect("glass sub-part");
        assert!(glass.material.transparent);
    }

    #[test]
    fn roof_facet_uv_basis_aligns_u_along_eave_and_v_down_slope() {
        let make_facet = |eave_a: Vec3, eave_b: Vec3, ridge_b: Vec3, ridge_a: Vec3| {
            let pts = vec![eave_a, eave_b, ridge_b, ridge_a];
            let n = (eave_b - eave_a).cross(ridge_a - eave_a).normalize();
            (pts, n)
        };

        // 4 cardinal orientations + 45-degree diagonal orientation
        let cases = [
            make_facet(
                Vec3::new(-3.0, -2.0, 2.5),
                Vec3::new(3.0, -2.0, 2.5),
                Vec3::new(3.0, 0.0, 3.5),
                Vec3::new(-3.0, 0.0, 3.5),
            ),
            make_facet(
                Vec3::new(3.0, 2.0, 2.5),
                Vec3::new(-3.0, 2.0, 2.5),
                Vec3::new(-3.0, 0.0, 3.5),
                Vec3::new(3.0, 0.0, 3.5),
            ),
            make_facet(
                Vec3::new(2.0, -3.0, 2.5),
                Vec3::new(2.0, 3.0, 2.5),
                Vec3::new(0.0, 3.0, 3.5),
                Vec3::new(0.0, -3.0, 3.5),
            ),
            make_facet(
                Vec3::new(-2.0, 3.0, 2.5),
                Vec3::new(-2.0, -3.0, 2.5),
                Vec3::new(0.0, -3.0, 3.5),
                Vec3::new(0.0, 3.0, 3.5),
            ),
            make_facet(
                Vec3::new(0.0, -3.0, 2.5),
                Vec3::new(3.0, 0.0, 2.5),
                Vec3::new(1.5, 1.5, 3.5),
                Vec3::new(-1.5, -1.5, 3.5),
            ),
        ];

        for (pts, n) in cases {
            assert!(n.z > 0.0);
            let (u, v, origin) = roof_facet_uv_basis(&pts, n);
            assert!((u.length() - 1.0).abs() < 1e-5);
            assert!((v.length() - 1.0).abs() < 1e-5);
            assert!(u.z.abs() < 1e-5, "u_axis should be horizontal: {u:?}");
            assert!(v.z < -1e-3, "v_axis should run down-slope: {v:?}");
            assert!(u.dot(v).abs() < 1e-5, "u and v must be orthogonal");
            assert!(
                u.cross(v).dot(n) > 0.999,
                "UV basis must be right-handed with normal"
            );
            assert!((origin.z - 2.5).abs() < 1e-5);

            // Eave vertices share constant v; ridge has strictly smaller v than eave.
            let v_eave_a = (pts[0] - origin).dot(v);
            let v_eave_b = (pts[1] - origin).dot(v);
            let v_ridge = (pts[2] - origin).dot(v);
            assert!((v_eave_a - v_eave_b).abs() < 1e-5);
            assert!(v_ridge < v_eave_a - 0.5);
        }
    }

    #[test]
    fn roof_mesher_orients_reversed_facets_aligns_hips_and_handles_flat_roof() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.fixtures.clear();
        scene.columns.clear();
        scene.beams.clear();
        scene.railings.clear();

        // Reversed (CW / downward-normal) facet + adjacent equal-pitch hip facet + flat facet.
        scene.roofs = vec![
            RoofIR {
                id: "roof_hip".into(),
                level_id: "lvl_1".into(),
                material: "standing_seam_metal".into(),
                thickness_m: 0.15,
                facets: vec![
                    // South-facing hip facet with intentionally reversed (CW) winding
                    RoofFacetIR {
                        vertices_m: vec![
                            [-3.0, -2.0, 2.5],
                            [-1.0, 0.0, 3.5],
                            [1.0, 0.0, 3.5],
                            [3.0, -2.0, 2.5],
                        ],
                        pitch_rise: 6.0,
                    },
                    // East-facing adjacent hip facet sharing ridge/hip vertex (3, -2, 2.5) -> (1, 0, 3.5)
                    RoofFacetIR {
                        vertices_m: vec![[3.0, -2.0, 2.5], [3.0, 2.0, 2.5], [1.0, 0.0, 3.5]],
                        pitch_rise: 6.0,
                    },
                ],
                gable_infills: vec![],
            },
            RoofIR {
                id: "roof_flat".into(),
                level_id: "lvl_1".into(),
                material: "asphalt_shingle".into(),
                thickness_m: 0.15,
                facets: vec![RoofFacetIR {
                    vertices_m: vec![
                        [0.0, 0.0, 3.0],
                        [6.0, 0.0, 3.0],
                        [6.0, 2.5, 3.0],
                        [0.0, 2.5, 3.0],
                    ],
                    pitch_rise: 0.0,
                }],
                gable_infills: vec![],
            },
        ];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let hip_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "roof_hip" && p.sub_part == "RoofDeck")
            .expect("hip roof deck");

        // Top vertices at z = 2.5 + 0.15 = 2.65 should all have v = 0, and peak vertices at
        // z = 3.5 + 0.15 = 3.65 on both equal-pitch facets should share identical negative v.
        let top_eave_vs: Vec<f32> = hip_part
            .vertices
            .iter()
            .filter(|v| (v.normal[2] > 0.5) && (v.pos[2] - 2.65).abs() < 1e-4)
            .map(|v| v.uv[1])
            .collect();
        assert!(!top_eave_vs.is_empty());
        for &vv in &top_eave_vs {
            assert!(vv.abs() < 1e-4, "eave vertex expected v=0, got {vv}");
        }
        let top_peak_vs: Vec<f32> = hip_part
            .vertices
            .iter()
            .filter(|v| (v.normal[2] > 0.5) && (v.pos[2] - 3.65).abs() < 1e-4)
            .map(|v| v.uv[1])
            .collect();
        assert!(top_peak_vs.len() >= 2);
        let first_peak_v = top_peak_vs[0];
        assert!(first_peak_v < -2.0);
        for &vv in &top_peak_vs {
            assert!(
                (vv - first_peak_v).abs() < 1e-4,
                "equal-pitch hip peak v mismatch: {vv} vs {first_peak_v}"
            );
        }

        // Flat roof fallback must produce finite, non-degenerate UVs aligned with longest edge.
        let flat_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "roof_flat" && p.sub_part == "RoofDeck")
            .expect("flat roof deck");
        let top_flat_us: Vec<f32> = flat_part
            .vertices
            .iter()
            .filter(|v| v.normal[2] > 0.5)
            .map(|v| v.uv[0])
            .collect();
        assert!(!top_flat_us.is_empty());
        let u_span = top_flat_us
            .iter()
            .copied()
            .fold(f32::NEG_INFINITY, f32::max)
            - top_flat_us.iter().copied().fold(f32::INFINITY, f32::min);
        assert!((u_span - 6.0).abs() < 1e-4);
    }

    #[test]
    fn sloped_bottom_gable_infill_meshes_with_world_z_uvs_and_skips_degenerate() {
        let mut scene = rich_scene();
        scene.roofs[0].gable_infills = vec![
            GableInfillIR {
                p_start_m: [0.0, 0.0],
                p_end_m: [2.0, 0.0],
                p_peak_m: [2.0, 0.0],
                z_base_m: 3.0,
                z_end_m: Some(2.0),
                z_peak_m: 3.5,
                thickness_m: 0.14,
                finish: "Hardie Lap Siding".into(),
                level_id: "lvl_1".into(),
                color: None,
                left_finish: String::new(),
                right_finish: String::new(),
                left_color: None,
                right_color: None,
            },
            // Zero-area degenerate triangle must be skipped cleanly.
            GableInfillIR {
                p_start_m: [0.0, 0.0],
                p_end_m: [2.0, 0.0],
                p_peak_m: [1.0, 0.0],
                z_base_m: 2.5,
                z_end_m: Some(2.5),
                z_peak_m: 2.5,
                thickness_m: 0.14,
                finish: "Brick".into(),
                level_id: "lvl_1".into(),
                color: None,
                left_finish: String::new(),
                right_finish: String::new(),
                left_color: None,
                right_color: None,
            },
        ];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let siding_gables: Vec<&crate::MeshPart> = built
            .parts
            .iter()
            .filter(|p| p.sub_part == "GableInfill" && p.material.name.contains("Hardie"))
            .collect();
        assert_eq!(siding_gables.len(), 1);
        assert!(!built
            .parts
            .iter()
            .any(|p| p.sub_part == "GableInfill" && p.material.name.contains("Brick")));

        let part = siding_gables[0];
        let zs: Vec<f32> = part.vertices.iter().map(|v| v.pos[2]).collect();
        assert!(zs.iter().any(|&z| (z - 2.0).abs() < 1e-4));
        assert!(zs.iter().any(|&z| (z - 3.0).abs() < 1e-4));
        assert!(zs.iter().any(|&z| (z - 3.5).abs() < 1e-4));
        // Face vertices should carry world-Z UVs (v == pos.z) and outward -Y / +Y normals.
        let mut saw_neg_y = false;
        let mut saw_pos_y = false;
        for v in &part.vertices {
            if v.normal[1] < -0.9 {
                saw_neg_y = true;
                assert!((v.uv[1] - v.pos[2]).abs() < 1e-4);
            } else if v.normal[1] > 0.9 {
                saw_pos_y = true;
                assert!((v.uv[1] - v.pos[2]).abs() < 1e-4);
            }
        }
        assert!(saw_neg_y && saw_pos_y);
    }

    #[test]
    fn upper_story_floor_emits_tucked_ceiling_soffit_material() {
        let mut scene = rich_scene();
        scene.levels.push(LevelIR {
            id: "lvl_2".into(),
            name: "Level 2".into(),
            elevation_m: 2.6924,
            height_m: 2.4384,
            floor_thickness_m: 0.254,
        });
        scene.rooms.push(RoomIR {
            id: "rm_up".into(),
            level_id: "lvl_2".into(),
            name: "Upper".into(),
            outer_m: vec![[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]],
            floor_outer_m: vec![],
            floor_holes_m: vec![],
            ceiling_holes_m: vec![],
            ceiling_facets_m: vec![],
            z_top_m: 2.6924,
            thickness_m: 0.254,
            ceiling_z_m: 5.1308,
            floor_pattern: "tile_24".into(),
            pattern_rotation_deg: 0.0,
            pattern_scale: 1.0,
            ceiling_pattern: String::new(),
            ceiling_pattern_rotation_deg: 0.0,
            ceiling_pattern_scale: 1.0,
            ceiling_color: None,
            guardrail_paths_m: vec![],
            guardrail_height_m: 0.9144,
            ceiling_slab_top_m: 0.0,
            ceiling_tray_inner_m: vec![],
            ceiling_gable_walls_m: vec![],
        });

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        // Ground-floor slab does not emit FloorSoffit.
        assert!(!built
            .parts
            .iter()
            .any(|p| p.entity_id == "rm_1" && p.sub_part == "FloorSoffit"));

        // Upper-story floor emits FloorSoffit with ceiling material tucked 2mm above raw_bot.
        let floor_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rm_up" && p.sub_part == "Floor")
            .expect("upper floor part");
        assert!(floor_part.vertices.iter().all(|v| v.normal[2] >= -0.5));
        assert!((floor_part.z_min_m - (2.4384 + 0.002)).abs() < 1e-4);

        let soffit_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rm_up" && p.sub_part == "FloorSoffit")
            .expect("upper floor soffit");
        assert!(!soffit_part.is_roof_or_ceiling);
        assert_eq!(soffit_part.material.name, ceiling_material().name);
        assert!((soffit_part.z_min_m - (2.4384 + 0.002)).abs() < 1e-4);
        assert!(soffit_part.vertices.iter().all(|v| v.normal[2] < -0.9));
    }

    #[test]
    fn flat_facet_in_ceiling_facets_extrudes_upward_from_ceiling_z() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.rooms.clear();
        scene.roofs.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.stairs.clear();
        scene.columns.clear();
        scene.beams.clear();
        scene.railings.clear();
        scene.custom_assets.clear();
        scene.levels = vec![LevelIR {
            id: "lvl_1".into(),
            name: "Level 1".into(),
            elevation_m: 0.0,
            height_m: 2.4384,
            floor_thickness_m: 0.254,
        }];
        scene.rooms = vec![RoomIR {
            id: "rm_partial".into(),
            level_id: "lvl_1".into(),
            name: "Kitchen".into(),
            outer_m: vec![[0.0, 0.0], [4.0, 0.0], [4.0, 4.0], [0.0, 4.0]],
            floor_outer_m: vec![],
            floor_holes_m: vec![],
            ceiling_holes_m: vec![],
            ceiling_facets_m: vec![
                vec![
                    [0.0, 0.0, 2.4384],
                    [4.0, 0.0, 2.4384],
                    [4.0, 2.0, 2.4384],
                    [0.0, 2.0, 2.4384],
                ],
                vec![
                    [0.0, 2.0, 2.4384],
                    [4.0, 2.0, 2.4384],
                    [4.0, 4.0, 2.10],
                    [0.0, 4.0, 2.10],
                ],
            ],
            z_top_m: 0.0,
            thickness_m: 0.1,
            ceiling_z_m: 2.4384,
            floor_pattern: "tile_24".into(),
            pattern_rotation_deg: 0.0,
            pattern_scale: 1.0,
            ceiling_pattern: String::new(),
            ceiling_pattern_rotation_deg: 0.0,
            ceiling_pattern_scale: 1.0,
            ceiling_color: None,
            guardrail_paths_m: vec![],
            guardrail_height_m: 0.9144,
            ceiling_slab_top_m: 0.0,
            ceiling_tray_inner_m: vec![],
            ceiling_gable_walls_m: vec![],
        }];
        scene.fixtures = vec![FixtureIR {
            id: "fx_rec".into(),
            level_id: "lvl_1".into(),
            symbol_type: "recessed_light".into(),
            category: "lighting_ventilation".into(),
            loc_m: [2.0, 1.0, 2.3876],
            rot_z_rad: 0.0,
            width_m: 0.1524,
            depth_m: 0.1524,
            height_m: 0.0508,
            has_countertop: false,
            countertop_overhang_m: 0.0,
            countertop_thickness_m: 0.0,
            countertop_material: String::new(),
            has_backsplash: false,
            fill_color: None,
            countertop_color: None,
            material_overrides: Default::default(),
            custom_glb_path: None,
            shower_specs: None,
        }];
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let ceil_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rm_partial" && p.sub_part == "Ceiling")
            .expect("ceiling part");
        // Flat facet (y < 2.0) extrudes upward from 2.4384 -> no vertex below 2.4384 in y < 1.9
        for v in &ceil_part.vertices {
            if v.pos[1] < 1.9 {
                assert!(
                    v.pos[2] >= 2.4384 - 1e-4,
                    "flat ceiling facet extruded downward at {:?}",
                    v.pos
                );
            }
        }
        // Sloped facet (y > 2.1) stays tucked below its sloped plane
        let sloped_min_z = ceil_part
            .vertices
            .iter()
            .filter(|v| v.pos[1] > 3.9)
            .map(|v| v.pos[2])
            .fold(f32::INFINITY, f32::min);
        assert!((sloped_min_z - (2.10 - 0.045)).abs() < 1e-3);

        // Recessed light diffuser bottom sits strictly below flat ceiling (2.4384)
        let diff_part = built
            .parts
            .iter()
            .find(|p| p.entity_id == "fx_rec" && p.material.is_emissive())
            .expect("diffuser");
        assert!(diff_part.z_min_m < 2.4384 - 0.01);
    }

    #[test]
    fn duplicate_coincident_wall_segment_is_emitted_once() {
        let mut scene = rich_scene();
        let base_wall = scene.walls[0].clone();

        // Identical duplicate wall with no opening cuts should lose to the cut wall.
        let mut dup_no_cuts = base_wall.clone();
        dup_no_cuts.id = "wall_n__dup_1".into();
        for seg in &mut dup_no_cuts.segments {
            seg.opening_cuts.clear();
        }

        // Rectangular unmitered wall and its 180°-reversed counterpart share one footprint.
        let mut rect_wall = base_wall.clone();
        rect_wall.id = "wall_rect_a".into();
        rect_wall.segments[0].start_m = [-3.0, 2.0];
        rect_wall.segments[0].end_m = [3.0, 2.0];
        rect_wall.segments[0].height_start_m = 2.4384;
        rect_wall.segments[0].height_end_m = 2.4384;
        rect_wall.segments[0].left_angle_rad = 0.0;
        rect_wall.segments[0].right_angle_rad = 0.0;
        rect_wall.segments[0].opening_cuts.clear();

        let mut rect_reversed = rect_wall.clone();
        rect_reversed.id = "wall_rect_b".into();
        rect_reversed.segments[0].start_m = [3.0, 2.0];
        rect_reversed.segments[0].end_m = [-3.0, 2.0];

        scene.walls = vec![dup_no_cuts, base_wall.clone(), rect_wall, rect_reversed];
        scene.openings.retain(|op| op.host_wall_id == base_wall.id);

        let mut state = SceneState::new();
        state.load_scene(scene).expect("valid scene");
        let built = build_scene_mesh(&state);

        let left_faces: Vec<&MeshPart> = built
            .parts
            .iter()
            .filter(|p| p.entity_kind == "wall" && p.sub_part == "LeftFace")
            .collect();
        let right_faces: Vec<&MeshPart> = built
            .parts
            .iter()
            .filter(|p| p.entity_kind == "wall" && p.sub_part == "RightFace")
            .collect();
        assert_eq!(left_faces.len(), 2);
        assert_eq!(right_faces.len(), 2);
        let emitted_ids: Vec<&str> = left_faces.iter().map(|p| p.entity_id.as_str()).collect();
        assert!(emitted_ids.contains(&base_wall.id.as_str()));
        assert!(emitted_ids.contains(&"wall_rect_a"));
    }

    #[test]
    fn meshes_framing_members_box_rolled_and_cylinder() {
        let stud = FramingMemberIR {
            id: "fm:stud_1".into(),
            level_id: "lvl_1".into(),
            system: "wall".into(),
            role: "stud".into(),
            label: "2x4 Stud".into(),
            start_m: [0.0, 0.0, 0.0],
            end_m: [0.0, 0.0, 2.35],
            width_m: 0.0381,
            depth_m: 0.0889,
            roll_rad: 0.5,
            shape: "box".into(),
            material: "spf".into(),
            color: None,
        };
        let p_stud = mesh_framing_member(&stud).unwrap();
        assert_eq!(p_stud.entity_id, "fm:stud_1");
        assert_eq!(p_stud.entity_kind, "framing_member");
        assert_eq!(p_stud.sub_part, "stud");
        assert!(!p_stud.is_wall);
        assert!(!p_stud.is_roof_or_ceiling);
        assert_eq!(p_stud.indices.len(), 36);

        let purlin = FramingMemberIR {
            id: "fm:purlin_1".into(),
            level_id: "lvl_1".into(),
            system: "roof".into(),
            role: "purlin".into(),
            label: "2x4 Flat Purlin".into(),
            start_m: [-3.0, 1.0, 4.0],
            end_m: [3.0, 1.0, 4.0],
            width_m: 0.0889,
            depth_m: 0.0381,
            roll_rad: 0.32175,
            shape: "box".into(),
            material: "spf".into(),
            color: Some([0.2, 0.6, 0.9]),
        };
        let p_purlin = mesh_framing_member(&purlin).unwrap();
        assert!((p_purlin.material.base_color[2] - 0.9).abs() < 1e-4);

        let pad = FramingMemberIR {
            id: "fm:pad_1".into(),
            level_id: "lvl_1".into(),
            system: "foundation".into(),
            role: "footing_pad".into(),
            label: "18\" Concrete Pad".into(),
            start_m: [0.0, 0.0, -1.2],
            end_m: [0.0, 0.0, -1.05],
            width_m: 0.4572,
            depth_m: 0.4572,
            roll_rad: 0.0,
            shape: "cylinder".into(),
            material: "concrete".into(),
            color: None,
        };
        let p_pad = mesh_framing_member(&pad).unwrap();
        assert_eq!(p_pad.material.style, crate::mesh::MaterialStyle::Concrete);
        assert!(p_pad.indices.len() >= 16 * 12);
    }

    #[test]
    fn footer_and_rim_band_tucked_below_finished_floor_plane() {
        let mut scene = rich_scene();
        let footer_z_top = scene.footers[0].z_top_m;
        let rim_z_bottom = 2.4384;
        let rim_height = 0.254;
        scene.rim_bands = vec![
            RimBandIR {
                id: "rim:lvl_2".into(),
                level_id: "lvl_2".into(),
                footprint_m: vec![[-2.0, -2.0], [2.0, -2.0], [2.0, 2.0], [-2.0, 2.0]],
                z_bottom_m: rim_z_bottom,
                height_m: rim_height,
                finish: "Hardie Lap Siding".into(),
                color: None,
            },
            RimBandIR {
                id: "porch_ext:front".into(),
                level_id: "lvl_1".into(),
                footprint_m: vec![[-2.0, -4.0], [2.0, -4.0], [2.0, -2.0], [-2.0, -2.0]],
                z_bottom_m: rim_z_bottom,
                height_m: rim_height,
                finish: "Hardie Lap Siding".into(),
                color: None,
            },
        ];

        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        let built = build_scene_mesh(&state);

        let footer = built
            .parts
            .iter()
            .find(|p| p.sub_part == "Footer")
            .expect("footer mesh part");
        assert!(
            footer.z_max_m <= (footer_z_top as f32) - 0.0025,
            "footer z_max_m={} expected <= {}",
            footer.z_max_m,
            footer_z_top - 0.0025
        );

        let rim = built
            .parts
            .iter()
            .find(|p| p.entity_id == "rim:lvl_2" && p.sub_part == "RimBand")
            .expect("structural rim band part");
        let expected_rim_top = rim_z_bottom + rim_height;
        assert!(
            rim.z_max_m <= (expected_rim_top as f32) - 0.0015,
            "rim z_max_m={} expected <= {}",
            rim.z_max_m,
            expected_rim_top - 0.0015
        );
        assert!(
            rim.z_min_m >= (rim_z_bottom as f32) + 0.0015,
            "rim z_min_m={} expected >= {}",
            rim.z_min_m,
            rim_z_bottom + 0.0015
        );

        let porch_ext = built
            .parts
            .iter()
            .find(|p| p.entity_id == "porch_ext:front" && p.sub_part == "RimBand")
            .expect("porch extension rim band part");
        assert!(
            (porch_ext.z_max_m - (expected_rim_top as f32)).abs() < 1e-4,
            "porch_ext z_max_m={} expected flush with {}",
            porch_ext.z_max_m,
            expected_rim_top
        );
        assert!(
            (porch_ext.z_min_m - (rim_z_bottom as f32)).abs() < 1e-4,
            "porch_ext z_min_m={} expected flush with {}",
            porch_ext.z_min_m,
            rim_z_bottom
        );
    }

    #[test]
    fn centered_wall_and_opening_span_half_thickness() {
        let mut scene = rich_scene();
        scene.walls = vec![WallIR {
            id: "w_center".into(),
            level_id: "lvl_1".into(),
            layer_id: "layer_0".into(),
            visible: true,
            locked: false,
            segments: vec![WallSegmentIR {
                seg_index: 0,
                start_m: [-2.0, 0.0],
                end_m: [2.0, 0.0],
                thickness_m: 0.15,
                height_start_m: 2.4,
                height_end_m: 2.4,
                left_angle_rad: 0.0,
                right_angle_rad: 0.0,
                exterior: true,
                left_finish: "Drywall".into(),
                right_finish: "Siding".into(),
                left_color: None,
                right_color: None,
                left_baseboard: false,
                right_baseboard: false,
                opening_cuts: vec![],
                ..Default::default()
            }],
            custom_3d_override: None,
        }];
        scene.openings = vec![OpeningIR {
            id: "op_center".into(),
            kind: "door".into(),
            host_wall_id: "w_center".into(),
            host_seg_index: 0,
            x_local_m: 1.5,
            z_local_m: 0.0,
            width_m: 0.9,
            depth_m: 0.15,
            height_m: 2.0,
            style: "single".into(),
            swing: "left".into(),
            orientation: "inswing".into(),
            ..Default::default()
        }];
        scene.rooms.clear();
        scene.footers.clear();
        scene.rim_bands.clear();

        let mut state = SceneState::new();
        state.load_scene(scene).expect("valid scene");
        let built = build_scene_mesh(&state);

        let left = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_center" && p.sub_part == "LeftFace")
            .expect("left face");
        let right = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_center" && p.sub_part == "RightFace")
            .expect("right face");
        assert!(left
            .vertices
            .iter()
            .all(|v| (v.pos[1] + 0.075).abs() < 1e-4));
        assert!(right
            .vertices
            .iter()
            .all(|v| (v.pos[1] - 0.075).abs() < 1e-4));

        let op_parts: Vec<&MeshPart> = built
            .parts
            .iter()
            .filter(|p| p.entity_id == "op_center")
            .collect();
        assert!(!op_parts.is_empty());
        let min_y = op_parts
            .iter()
            .flat_map(|p| p.vertices.iter())
            .map(|v| v.pos[1])
            .fold(f32::INFINITY, f32::min);
        let max_y = op_parts
            .iter()
            .flat_map(|p| p.vertices.iter())
            .map(|v| v.pos[1])
            .fold(f32::NEG_INFINITY, f32::max);
        let center_y = 0.5 * (min_y + max_y);
        assert!(
            center_y.abs() < 0.02,
            "expected opening centered near y=0, got [{min_y}, {max_y}]"
        );
    }

    #[test]
    fn room_floor_outer_m_overrides_slab_only_not_ceiling() {
        let mut scene = rich_scene();
        scene.walls.clear();
        scene.openings.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.rooms = vec![RoomIR {
            id: "r_exp".into(),
            level_id: "lvl_1".into(),
            name: "Bath".into(),
            outer_m: vec![[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]],
            floor_outer_m: vec![[-0.1, -0.1], [2.1, -0.1], [2.1, 2.1], [-0.1, 2.1]],
            floor_holes_m: vec![],
            ceiling_holes_m: vec![],
            ceiling_facets_m: vec![],
            z_top_m: 0.0,
            thickness_m: 0.25,
            ceiling_z_m: 2.4,
            floor_pattern: "tile".into(),
            pattern_rotation_deg: 0.0,
            pattern_scale: 1.0,
            ceiling_pattern: String::new(),
            ceiling_pattern_rotation_deg: 0.0,
            ceiling_pattern_scale: 1.0,
            ceiling_color: None,
            guardrail_paths_m: vec![],
            guardrail_height_m: 0.9144,
            ceiling_slab_top_m: 0.0,
            ceiling_tray_inner_m: vec![],
            ceiling_gable_walls_m: vec![],
        }];

        let mut state = SceneState::new();
        state.load_scene(scene).expect("valid scene");
        let built = build_scene_mesh(&state);

        let floor = built
            .parts
            .iter()
            .find(|p| p.entity_id == "r_exp" && p.sub_part == "Floor")
            .expect("floor part");
        let ceil = built
            .parts
            .iter()
            .find(|p| p.entity_id == "r_exp" && p.sub_part == "Ceiling")
            .expect("ceiling part");

        let f_min_x = floor
            .vertices
            .iter()
            .map(|v| v.pos[0])
            .fold(f32::INFINITY, f32::min);
        let f_max_x = floor
            .vertices
            .iter()
            .map(|v| v.pos[0])
            .fold(f32::NEG_INFINITY, f32::max);
        let c_min_x = ceil
            .vertices
            .iter()
            .map(|v| v.pos[0])
            .fold(f32::INFINITY, f32::min);
        let c_max_x = ceil
            .vertices
            .iter()
            .map(|v| v.pos[0])
            .fold(f32::NEG_INFINITY, f32::max);

        assert!((f_min_x + 0.1).abs() < 1e-4 && (f_max_x - 2.1).abs() < 1e-4);
        assert!(c_min_x.abs() < 1e-4 && (c_max_x - 2.0).abs() < 1e-4);
    }

    #[test]
    fn baseboards_skip_door_openings_and_inward_miter_stubs_but_span_windows() {
        let mut scene = rich_scene();
        scene.openings.clear();
        scene.rooms.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.walls = vec![
            WallIR {
                id: "w_bb".into(),
                level_id: "lvl_1".into(),
                layer_id: "layer_0".into(),
                visible: true,
                locked: false,
                custom_3d_override: None,
                segments: vec![WallSegmentIR {
                    seg_index: 0,
                    start_m: [0.0, 0.0],
                    end_m: [4.0, 0.0],
                    thickness_m: 0.15,
                    height_start_m: 2.4,
                    height_end_m: 2.4,
                    left_angle_rad: 0.0,
                    right_angle_rad: 0.0,
                    exterior: false,
                    left_finish: "Drywall".into(),
                    right_finish: "Drywall".into(),
                    left_color: None,
                    right_color: None,
                    left_baseboard: true,
                    right_baseboard: true,
                    opening_cuts: vec![
                        OpeningCutIR {
                            opening_id: "d_1".into(),
                            x0_m: 1.0,
                            x1_m: 1.9,
                            z0_m: 0.0,
                            z1_m: 2.03,
                        },
                        OpeningCutIR {
                            opening_id: "win_1".into(),
                            x0_m: 2.5,
                            x1_m: 3.4,
                            z0_m: 0.9,
                            z1_m: 2.0,
                        },
                    ],
                    ..Default::default()
                }],
            },
            WallIR {
                id: "w_bb_miter".into(),
                level_id: "lvl_1".into(),
                layer_id: "layer_0".into(),
                visible: true,
                locked: false,
                custom_3d_override: None,
                segments: vec![WallSegmentIR {
                    seg_index: 0,
                    start_m: [0.0, 2.0],
                    end_m: [3.0, 2.0],
                    thickness_m: 0.15,
                    height_start_m: 2.4,
                    height_end_m: 2.4,
                    left_angle_rad: -std::f64::consts::FRAC_PI_4,
                    right_angle_rad: 0.0,
                    exterior: false,
                    left_finish: "Drywall".into(),
                    right_finish: "Drywall".into(),
                    left_color: None,
                    right_color: None,
                    left_baseboard: true,
                    right_baseboard: true,
                    opening_cuts: vec![OpeningCutIR {
                        opening_id: "d_corner".into(),
                        x0_m: 0.04,
                        x1_m: 0.94,
                        z0_m: 0.0,
                        z1_m: 2.03,
                    }],
                    ..Default::default()
                }],
            },
        ];

        let mut state = SceneState::new();
        state.load_scene(scene).expect("valid scene");
        let built = build_scene_mesh(&state);

        let bb_main = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_bb" && p.sub_part == "Baseboard")
            .expect("baseboard on w_bb");
        assert!(
            bb_main
                .vertices
                .iter()
                .all(|v| v.pos[0] <= 1.0 + 1e-3 || v.pos[0] >= 1.9 - 1e-3),
            "baseboard intruded into door opening [1.0, 1.9]"
        );
        // Window opening [2.5, 3.4] sits above floor, so baseboard runs continuously [1.9, 4.0].
        assert!(
            bb_main
                .vertices
                .iter()
                .any(|v| (v.pos[0] - 1.9).abs() < 1e-3),
            "expected baseboard starting at door end 1.9"
        );
        assert!(
            bb_main
                .vertices
                .iter()
                .any(|v| (v.pos[0] - 4.0).abs() < 1e-3),
            "expected baseboard reaching wall end 4.0 under window"
        );
        assert!(
            bb_main
                .vertices
                .iter()
                .all(|v| (v.pos[0] - 2.5).abs() > 1e-2 && (v.pos[0] - 3.4).abs() > 1e-2),
            "baseboard should not split at elevated window opening [2.5, 3.4]"
        );

        let bb_miter = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_bb_miter" && p.sub_part == "Baseboard")
            .expect("baseboard on w_bb_miter");
        assert!(
            bb_miter
                .vertices
                .iter()
                .all(|v| v.pos[0] <= 0.04 + 1e-3 || v.pos[0] >= 0.94 - 1e-3),
            "inward-mitered baseboard stub intruded into corner door opening [0.04, 0.94]"
        );
    }

    #[test]
    fn wall_moldings_and_backsplash_bands_emit_expected_parts() {
        let mut scene = rich_scene();
        scene.openings.clear();
        scene.rooms.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.walls = vec![WallIR {
            id: "w_mold".into(),
            level_id: "lvl_1".into(),
            layer_id: "layer_0".into(),
            visible: true,
            locked: false,
            custom_3d_override: None,
            segments: vec![WallSegmentIR {
                start_m: [0.0, 0.0],
                end_m: [4.0, 0.0],
                thickness_m: 0.14,
                height_start_m: 2.4384,
                height_end_m: 2.4384,
                left_baseboard: true,
                baseboard_profile: "victorian".into(),
                left_crown: "colonial".into(),
                left_chair_rail: "wainscot_cap".into(),
                left_tile_pattern: "subway".into(),
                left_tile_zone: "backsplash".into(),
                right_tile_pattern: "hex".into(),
                right_tile_zone: "full".into(),
                opening_cuts: vec![OpeningCutIR {
                    opening_id: "d_mid".into(),
                    x0_m: 1.5,
                    x1_m: 2.4,
                    z0_m: 0.0,
                    z1_m: 2.03,
                }],
                ..Default::default()
            }],
        }];
        let mut state = SceneState::new();
        state.load_scene(scene).expect("valid scene");
        let built = build_scene_mesh(&state);

        let trim = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_mold" && p.sub_part == "Baseboard")
            .expect("trim part");
        assert!(trim.indices.len() > 24);

        let bs = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_mold" && p.sub_part == "LeftBacksplash")
            .expect("backsplash band");
        assert!((bs.z_min_m - 0.9144).abs() < 1e-3);
        assert!((bs.z_max_m - 1.3716).abs() < 1e-3);
        assert!(bs
            .vertices
            .iter()
            .all(|v| v.pos[0] <= 1.5 + 1e-3 || v.pos[0] >= 2.4 - 1e-3));

        let right_face = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_mold" && p.sub_part == "RightFace")
            .expect("right face");
        assert_eq!(right_face.material.style, MaterialStyle::TileHex);
    }

    #[test]
    fn bare_studs_wall_emits_framing_and_backing_without_drywall_or_baseboard() {
        let mut scene = rich_scene();
        scene.openings.clear();
        scene.rooms.clear();
        scene.footers.clear();
        scene.rim_bands.clear();
        scene.levels = vec![LevelIR {
            id: "lvl_0".into(),
            name: "Level 1".into(),
            elevation_m: 0.0,
            height_m: 2.4384,
            floor_thickness_m: 0.25,
        }];
        scene.walls = vec![WallIR {
            id: "w_shed".into(),
            level_id: "lvl_0".into(),
            layer_id: "l_0".into(),
            visible: true,
            locked: false,
            custom_3d_override: None,
            segments: vec![WallSegmentIR {
                seg_index: 0,
                start_m: [0.0, 0.0],
                end_m: [3.6576, 0.0], // 12 ft
                thickness_m: 0.14,
                height_start_m: 2.4384,
                height_end_m: 2.4384,
                exterior: true,
                left_finish: "Bare Studs".into(),
                right_finish: "T-111 Siding".into(),
                left_baseboard: true,
                stud_spacing_m: 0.4064,
                ..Default::default()
            }],
        }];
        let mut state = SceneState::new();
        state.load_scene(scene).expect("valid scene");
        let built = build_scene_mesh(&state);

        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_id == "w_shed" && p.sub_part == "BareFraming"));
        assert!(built
            .parts
            .iter()
            .any(|p| p.entity_id == "w_shed" && p.sub_part == "BareBacking"));
        let right = built
            .parts
            .iter()
            .find(|p| p.entity_id == "w_shed" && p.sub_part == "RightFace")
            .expect("t111 exterior face");
        assert_eq!(
            right.material.albedo_texture.as_deref(),
            Some("builtin/t111_siding/albedo")
        );
        assert!(built
            .parts
            .iter()
            .all(|p| !(p.entity_id == "w_shed" && p.sub_part == "LeftFace")));
        assert!(built
            .parts
            .iter()
            .all(|p| !(p.entity_id == "w_shed" && p.sub_part == "Baseboard")));
    }
}
