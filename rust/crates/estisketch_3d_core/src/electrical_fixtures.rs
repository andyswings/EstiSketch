//! Procedural 3D builders for electrical outlets, switches, panels, and extended lighting.
//!
//! All dimensions are in **meters** in a Z-up frame matching [`FixtureIR`](crate::scene_ir::FixtureIR):
//! `+Y` sits against the host wall and `-Y` projects into the room.

use std::f32::consts::{FRAC_PI_3, FRAC_PI_4, TAU};

use glam::Vec3;

use crate::fixtures::PartBag;
use crate::materials::{
    brass_hardware_material, electrical_panel_material, hardware_material, trim_material,
    vent_grille_material, wood_furniture_material,
};
use crate::scene_ir::FixtureIR;

/// Build 3D procedural geometry into `bag` for electrical or extended lighting symbols.
#[allow(clippy::too_many_arguments)]
pub(crate) fn build_electrical_or_lighting_fixture(
    bag: &mut PartBag,
    fx: &FixtureIR,
    sym: &str,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    match sym {
        "outlet_duplex" | "outlet_gfci" | "outlet_quad" | "outlet_240v" | "outlet_weatherproof" => {
            build_electrical_outlet(bag, fx, sym, origin, rot, w, d, h)
        }
        "outlet_floor" => build_floor_outlet(bag, fx, origin, rot, w, d, h),
        "switch_single" | "switch_3way" | "switch_dimmer" => {
            build_electrical_switch(bag, fx, sym, origin, rot, w, d, h);
        }
        "electrical_panel" | "electrical_subpanel" => {
            build_electrical_panel(bag, fx, sym, origin, rot, w, d, h);
        }
        "ceiling_fan" => build_ceiling_fan(bag, fx, origin, rot, w, d, h),
        "pendant_light" => build_pendant_light(bag, fx, origin, rot, w, d, h),
        "chandelier" => build_chandelier(bag, fx, origin, rot, w, d, h),
        "exterior_wall_light" => build_exterior_wall_light(bag, fx, origin, rot, w, d, h),
        "smoke_detector" => build_smoke_detector(bag, fx, origin, rot, w, d, h),
        _ => {}
    }
}

#[allow(clippy::too_many_arguments)]
fn build_electrical_outlet(
    bag: &mut PartBag,
    fx: &FixtureIR,
    sym: &str,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let is_quad = sym == "outlet_quad";
    let plate_w = (if is_quad { 0.118_f32 } else { 0.075_f32 }).min(w);
    let plate_h = h.clamp(0.10, 0.14);
    let plate_d = 0.010f32.min(d * 0.45);
    let plate_y = d * 0.5 - plate_d * 0.5;

    // Beveled wall plate flush against +Y host wall
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, plate_y, h * 0.5),
        Vec3::new(plate_w, plate_d, plate_h),
        0.0025,
    );

    let front_y = d * 0.5 - plate_d;
    let recep_d = 0.004;
    let recep_w = if is_quad {
        (plate_w * 0.28).max(0.022)
    } else {
        (plate_w * 0.44).max(0.024)
    };
    let z_lo = h * 0.5 - plate_h * 0.22;
    let z_hi = h * 0.5 + plate_h * 0.22;

    if is_quad {
        for sx in [-plate_w * 0.23, plate_w * 0.23] {
            for sz in [z_lo, z_hi] {
                bag.dark_glass.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(sx, front_y - recep_d * 0.5, sz),
                    Vec3::new(recep_w, recep_d, (plate_h * 0.20).max(0.018)),
                );
            }
        }
    } else if sym == "outlet_240v" {
        let boss_sz = (plate_w * 0.62).min(plate_h * 0.52).max(0.036);
        bag.dark_glass.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, front_y - 0.004, h * 0.5),
            Vec3::new(boss_sz, 0.008, boss_sz),
            0.003,
        );
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, front_y - 0.009, h * 0.5),
            Vec3::new(boss_sz * 0.55, 0.003, boss_sz * 0.55),
        );
    } else {
        for sz in [z_lo, z_hi] {
            bag.dark_glass.push_oriented_box(
                origin,
                rot,
                Vec3::new(0.0, front_y - recep_d * 0.5, sz),
                Vec3::new(recep_w, recep_d, (plate_h * 0.22).max(0.018)),
            );
        }
        if sym == "outlet_gfci" {
            for btn_z in [h * 0.5 - 0.008, h * 0.5 + 0.008] {
                bag.accent.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(0.0, front_y - recep_d * 0.7, btn_z),
                    Vec3::new(recep_w * 0.50, 0.004, 0.008),
                );
            }
        }
    }

    if sym == "outlet_weatherproof" {
        // Hinged translucent weatherproof bubble cover over plate
        let cover_d = 0.028f32.min(d * 0.45);
        bag.accent.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, front_y - 0.003, h * 0.5 + plate_h * 0.48),
            Vec3::new(plate_w * 0.96, 0.008, 0.008),
        );
        bag.clear_glass.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, front_y - cover_d * 0.5, h * 0.5),
            Vec3::new(plate_w * 0.92, cover_d, plate_h * 0.88),
            0.004,
        );
    }
}

fn build_floor_outlet(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = brass_hardware_material(fx.fill_color);
    let plate_h = (h * 0.65).max(0.006);
    let cap_h = (h - plate_h).max(0.004);
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, plate_h * 0.5),
        Vec3::new(w * 0.90, d * 0.90, plate_h),
        0.003,
    );
    let ring_r = 0.5 * w.min(d) * 0.62;
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, plate_h * 0.85),
        [ring_r, ring_r * 0.96],
        cap_h,
        20,
    );
    for sx in [-ring_r * 0.34, ring_r * 0.34] {
        bag.dark_glass.push_oriented_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, h - 0.001),
            Vec3::new(ring_r * 0.36, ring_r * 0.55, 0.004),
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn build_electrical_switch(
    bag: &mut PartBag,
    fx: &FixtureIR,
    sym: &str,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let plate_w = 0.075f32.min(w);
    let plate_h = h.clamp(0.10, 0.14);
    let plate_d = 0.010f32.min(d * 0.45);
    let plate_y = d * 0.5 - plate_d * 0.5;
    let front_y = d * 0.5 - plate_d;

    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, plate_y, h * 0.5),
        Vec3::new(plate_w, plate_d, plate_h),
        0.0025,
    );

    // Inner decora frame bezel
    bag.accent.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, front_y - 0.0015, h * 0.5),
        Vec3::new(plate_w * 0.46, 0.003, plate_h * 0.62),
    );

    if sym == "switch_dimmer" {
        // Vertical slider track on side + wide paddle
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(-plate_w * 0.06, front_y - 0.005, h * 0.5),
            Vec3::new(plate_w * 0.28, 0.008, plate_h * 0.52),
            0.002,
        );
        bag.dark_glass.push_oriented_box(
            origin,
            rot,
            Vec3::new(plate_w * 0.15, front_y - 0.004, h * 0.5),
            Vec3::new(0.006, 0.005, plate_h * 0.46),
        );
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(plate_w * 0.15, front_y - 0.009, h * 0.56),
            Vec3::new(0.012, 0.008, 0.012),
        );
    } else {
        // Rocker paddle for single-pole or 3-way switch
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, front_y - 0.006, h * 0.5),
            Vec3::new(plate_w * 0.34, 0.010, plate_h * 0.52),
            0.002,
        );
        if sym == "switch_3way" {
            bag.dark_glass.push_oriented_box(
                origin,
                rot,
                Vec3::new(0.0, front_y - 0.011, h * 0.5 + plate_h * 0.16),
                Vec3::new(plate_w * 0.18, 0.003, 0.005),
            );
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn build_electrical_panel(
    bag: &mut PartBag,
    fx: &FixtureIR,
    sym: &str,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = electrical_panel_material(fx.fill_color);
    let box_d = (d * 0.72).clamp(0.05, d);
    let box_y = d * 0.5 - box_d * 0.5;
    let door_y = d * 0.5 - box_d - 0.005;

    // Steel enclosure cabinet flush against +Y host wall
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, box_y, h * 0.5),
        Vec3::new(w, box_d, h),
        0.004,
    );
    // Slightly proud perimeter trim collar + recessed door leaf
    bag.accent.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, door_y + 0.002, h * 0.5),
        Vec3::new((w * 0.96).max(0.05), 0.004, (h * 0.96).max(0.05)),
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, door_y - 0.003, h * 0.5),
        Vec3::new((w * 0.86).max(0.04), 0.008, (h * 0.90).max(0.04)),
        0.002,
    );
    // Chrome latch handle & directory badge
    let latch_x = if sym == "electrical_panel" {
        w * 0.28
    } else {
        w * 0.22
    };
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(latch_x, door_y - 0.011, h * 0.5),
        Vec3::new(0.022, 0.012, 0.055_f32.min(h * 0.22)),
        0.002,
    );
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, door_y - 0.008, h * 0.80),
        Vec3::new(w * 0.34, 0.003, (h * 0.08).clamp(0.018, 0.045)),
    );
}

fn build_ceiling_fan(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = if fx.fill_color.is_some() {
        electrical_panel_material(fx.fill_color)
    } else {
        hardware_material()
    };
    bag.soft_mat = wood_furniture_material(None);
    let outer_r = 0.5 * w.min(d);
    let canopy_h = (h * 0.14).clamp(0.025, 0.055);
    let motor_r = (outer_r * 0.22).clamp(0.09, 0.15);

    // Ceiling canopy at top (z = h)
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - canopy_h),
        [motor_r * 0.55, motor_r * 0.72],
        canopy_h,
        18,
    );
    // Downrod stem
    let rod_bot = h * 0.48;
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, rod_bot),
        [0.014, 0.014],
        (h - canopy_h - rod_bot).max(0.02),
        12,
    );
    // Motor housing drum
    let motor_bot = h * 0.24;
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, motor_bot),
        [motor_r * 0.94, motor_r],
        (h * 0.30).max(0.04),
        20,
    );
    // 5 radial wood fan blades
    let blade_len = (outer_r - motor_r * 0.65).max(0.08);
    let mid_r = motor_r * 0.65 + blade_len * 0.5;
    let blade_w = (outer_r * 0.18).clamp(0.06, 0.14);
    let blade_h = (h * 0.05).clamp(0.008, 0.018);
    let blade_z = motor_bot + h * 0.14;
    for idx in 0..5 {
        let ang = (idx as f32) * (TAU / 5.0);
        bag.soft.push_beveled_box(
            origin,
            rot + ang,
            Vec3::new(mid_r, 0.0, blade_z),
            Vec3::new(blade_len, blade_w, blade_h),
            0.003,
        );
    }
    // Frosted under-light diffuser dome
    bag.luminous.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, 0.0),
        [motor_r * 0.42, motor_r * 0.68],
        motor_bot.max(0.03),
        18,
    );
}

fn build_pendant_light(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = if fx.fill_color.is_some() {
        electrical_panel_material(fx.fill_color)
    } else {
        hardware_material()
    };
    let outer_r = 0.5 * w.min(d);
    let canopy_h = (h * 0.10).clamp(0.02, 0.045);
    let shade_top = h * 0.44;
    let shade_bot = h * 0.10;

    // Ceiling canopy at top
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - canopy_h),
        [outer_r * 0.34, outer_r * 0.42],
        canopy_h,
        16,
    );
    // Drop cord / rod
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, shade_top),
        [0.010, 0.010],
        (h - canopy_h - shade_top).max(0.02),
        10,
    );
    // Flared pendant shade & luminous bulb diffuser
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, shade_bot),
        [outer_r * 0.88, outer_r * 0.32],
        (shade_top - shade_bot).max(0.04),
        20,
    );
    bag.luminous.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, 0.0),
        [outer_r * 0.32, outer_r * 0.52],
        (shade_bot + h * 0.10).max(0.025),
        16,
    );
}

fn build_chandelier(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = if fx.fill_color.is_some() {
        electrical_panel_material(fx.fill_color)
    } else {
        hardware_material()
    };
    let outer_r = 0.5 * w.min(d);
    let canopy_h = (h * 0.10).clamp(0.025, 0.05);
    let hub_z = h * 0.18;

    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - canopy_h),
        [0.055, 0.070],
        canopy_h,
        16,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, hub_z + h * 0.08),
        [0.015, 0.015],
        (h - canopy_h - hub_z).max(0.04),
        12,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, hub_z),
        [outer_r * 0.15, outer_r * 0.18],
        (h * 0.16).max(0.04),
        16,
    );

    let arm_r = outer_r * 0.78;
    let arm_len = (arm_r - outer_r * 0.14).max(0.04);
    let arm_mid = outer_r * 0.14 + arm_len * 0.5;
    let globe_r = (outer_r * 0.12).clamp(0.025, 0.055);
    for idx in 0..6 {
        let ang = (idx as f32) * FRAC_PI_3;
        bag.metal.push_oriented_box(
            origin,
            rot + ang,
            Vec3::new(arm_mid, 0.0, hub_z + h * 0.05),
            Vec3::new(arm_len, 0.018, 0.018),
        );
        let gx = arm_r;
        bag.metal.push_cylinder(
            origin,
            rot + ang,
            Vec3::new(gx, 0.0, hub_z + h * 0.05),
            [globe_r * 0.80, globe_r * 1.05],
            (h * 0.06).max(0.016),
            12,
        );
        bag.luminous.push_cylinder(
            origin,
            rot + ang,
            Vec3::new(gx, 0.0, hub_z + h * 0.10),
            [globe_r * 0.85, globe_r * 0.65],
            (h * 0.24).max(0.05),
            14,
        );
    }
}

fn build_exterior_wall_light(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = if fx.fill_color.is_some() {
        electrical_panel_material(fx.fill_color)
    } else {
        trim_material()
    };
    let plate_d = (d * 0.15).clamp(0.014, 0.030);
    let back_y = d * 0.5 - plate_d * 0.5;
    let body_y = -d * 0.12;

    // Wall mounting backplate flush against +Y host wall
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, back_y, h * 0.56),
        Vec3::new((w * 0.62).max(0.05), plate_d, (h * 0.54).max(0.06)),
        0.003,
    );
    // Forward upper arm from backplate to lantern body
    let arm_len = ((d * 0.5 - plate_d) - body_y).max(0.02);
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, body_y + arm_len * 0.5, h * 0.66),
        Vec3::new(0.026, arm_len, 0.024),
    );
    // Lantern glass cage core
    let cage_w = (w * 0.64).min(d * 0.62).max(0.06);
    let cage_h = (h * 0.56).max(0.08);
    let cage_z = h * 0.42;
    bag.luminous.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, body_y, cage_z),
        Vec3::new(cage_w * 0.84, cage_w * 0.84, cage_h * 0.90),
    );
    // 4 vertical lantern corner posts + peaked roof cap + finial
    let post_t = (cage_w * 0.11).clamp(0.008, 0.018);
    let off = cage_w * 0.5 - post_t * 0.5;
    for px in [-off, off] {
        for py in [body_y - off, body_y + off] {
            bag.metal.push_oriented_box(
                origin,
                rot,
                Vec3::new(px, py, cage_z),
                Vec3::new(post_t, post_t, cage_h),
            );
        }
    }
    bag.metal.push_cylinder(
        origin,
        rot + FRAC_PI_4,
        Vec3::new(0.0, body_y, cage_z + cage_h * 0.5),
        [cage_w * 0.82, cage_w * 0.18],
        (h * 0.22).max(0.03),
        6,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, body_y, 0.0),
        [post_t * 0.7, post_t * 1.4],
        (h * 0.14).max(0.015),
        10,
    );
}

fn build_smoke_detector(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let outer_r = 0.5 * w.min(d) * 0.92;
    let base_h = (h * 0.55).max(0.010);

    // Upper ceiling base disk
    bag.primary.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - base_h),
        [outer_r, outer_r * 0.96],
        base_h,
        20,
    );
    // Tapered lower cap + recessed acoustic vent ring + LED test bezel
    bag.primary.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.12),
        [outer_r * 0.74, outer_r * 0.86],
        (h - base_h * 0.7).max(0.008),
        20,
    );
    bag.dark_glass.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, 0.0),
        [outer_r * 0.46, outer_r * 0.48],
        (h * 0.16).max(0.004),
        16,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(outer_r * 0.58, 0.0, h * 0.06),
        [0.006, 0.006],
        (h * 0.10).max(0.004),
        10,
    );
}
