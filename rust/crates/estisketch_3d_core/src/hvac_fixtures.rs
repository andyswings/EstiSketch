//! Procedural 3D builders for HVAC registers, grilles, diffusers, thermostats, and mini-splits.
//!
//! All coordinates use **meters** in a Z-up frame matching [`FixtureIR`](crate::scene_ir::FixtureIR):
//! `+Y` faces the host wall and `-Y` projects into the room.

use glam::Vec3;

use crate::fixtures::PartBag;
use crate::materials::{
    electrical_panel_material, hardware_material, trim_material, vent_grille_material,
};
use crate::scene_ir::FixtureIR;

/// Build 3D procedural geometry into `bag` for any HVAC register, diffuser, grille, or control.
#[allow(clippy::too_many_arguments)]
pub(crate) fn build_hvac_fixture(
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
        "hvac_supply_floor" => build_floor_supply_register(bag, fx, origin, rot, w, d, h),
        "hvac_supply_ceiling" => build_ceiling_supply_diffuser(bag, fx, origin, rot, w, d, h),
        "hvac_supply_wall" | "hvac_return_wall" => {
            build_wall_register_or_return(bag, fx, sym == "hvac_return_wall", origin, rot, w, d, h);
        }
        "hvac_return_ceiling" => build_ceiling_return_grille(bag, fx, origin, rot, w, d, h),
        "thermostat_wall" => build_wall_thermostat(bag, fx, origin, rot, w, d, h),
        "mini_split_indoor" => build_mini_split_indoor(bag, fx, origin, rot, w, d, h),
        _ => {}
    }
}

fn build_floor_supply_register(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = if fx.fill_color.is_some() {
        vent_grille_material(fx.fill_color)
    } else {
        electrical_panel_material(None)
    };
    let flange_h = (h * 0.65).max(0.008);
    let inner_w = (w * 0.82).max(0.04);
    let inner_d = (d * 0.72).max(0.03);
    let frame_d = ((d - inner_d) * 0.5).max(0.010);
    let frame_w = ((w - inner_w) * 0.5).max(0.012);

    // Outer perimeter bezel rails flush on floor (z = 0..flange_h)
    for sy in [-d * 0.5 + frame_d * 0.5, d * 0.5 - frame_d * 0.5] {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, sy, flange_h * 0.5),
            Vec3::new(w, frame_d, flange_h),
            0.002,
        );
    }
    for sx in [-w * 0.5 + frame_w * 0.5, w * 0.5 - frame_w * 0.5] {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, flange_h * 0.5),
            Vec3::new(frame_w, inner_d, flange_h),
            0.002,
        );
    }

    // Recessed dark duct plenum cavity
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, flange_h * 0.36),
        Vec3::new(inner_w, inner_d, (flange_h * 0.55).max(0.006)),
    );

    // 5 directional louver fins + center damper lever tab
    let fin_count = 5usize;
    let step = inner_w / (fin_count as f32 + 1.0);
    let fin_h = (h * 0.55).max(0.008);
    let fin_z = h - fin_h * 0.5;
    for idx in 1..=fin_count {
        let fx_pos = -inner_w * 0.5 + (idx as f32) * step;
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(fx_pos, 0.0, fin_z),
            Vec3::new(0.006, inner_d, fin_h),
        );
    }
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(inner_w * 0.36, 0.0, h * 0.88),
        Vec3::new(0.016, 0.012, 0.008),
    );
}

fn build_ceiling_supply_diffuser(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let rim_h = (h * 0.32).clamp(0.008, h * 0.45);

    // Flush ceiling perimeter plate at z = h - rim_h..h
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - rim_h * 0.5),
        Vec3::new(w, d, rim_h),
        0.003,
    );
    // Dark recessed plenum neck behind diffuser louvers
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.52),
        Vec3::new(
            (w * 0.82).max(0.04),
            (d * 0.82).max(0.04),
            (h * 0.42).max(0.008),
        ),
    );
    // 3 nested square deflector tiers tapering downward toward z = 0
    for (idx, frac) in [(0usize, 0.84_f32), (1, 0.58), (2, 0.32)] {
        let tier_h = (h * 0.22).max(0.008);
        let z_center = (h - rim_h * 0.9 - (idx as f32 + 0.5) * tier_h * 0.9).max(tier_h * 0.5);
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, z_center),
            Vec3::new(w * frac, d * frac, tier_h),
            0.002,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn build_wall_register_or_return(
    bag: &mut PartBag,
    fx: &FixtureIR,
    is_return: bool,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let plate_d = 0.018_f32.min(d * 0.45);
    let frame_y = d * 0.5 - plate_d * 0.5;
    let front_y = d * 0.5 - plate_d;

    let frame_w = (w * 0.07).clamp(0.012, 0.028);
    let frame_h = (h * 0.09).clamp(0.012, 0.028);
    let inner_w = (w - 2.0 * frame_w).max(0.03);
    let inner_h = (h - 2.0 * frame_h).max(0.03);

    // 4-piece flush wall grille frame against +Y wall
    for sz in [frame_h * 0.5, h - frame_h * 0.5] {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, frame_y, sz),
            Vec3::new(w, plate_d, frame_h),
            0.002,
        );
    }
    for sx in [-w * 0.5 + frame_w * 0.5, w * 0.5 - frame_w * 0.5] {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(sx, frame_y, h * 0.5),
            Vec3::new(frame_w, plate_d, inner_h),
            0.002,
        );
    }

    // Dark recessed duct boot backing inside frame
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - plate_d * 0.35, h * 0.5),
        Vec3::new(inner_w, (plate_d * 0.5).max(0.004), inner_h),
    );

    // Horizontal intake/supply louver slats
    let slat_count = if is_return { 7usize } else { 4usize };
    let step_z = inner_h / (slat_count as f32 + 1.0);
    let slat_h = (step_z * 0.36).clamp(0.005, 0.014);
    for idx in 1..=slat_count {
        let sz = frame_h + (idx as f32) * step_z;
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, front_y + plate_d * 0.35, sz),
            Vec3::new(inner_w, plate_d * 0.55, slat_h),
        );
    }

    // Small louver fastener latches
    for sx in [-w * 0.42, w * 0.42] {
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(sx, front_y - 0.001, h * 0.5),
            Vec3::new(0.008, 0.003, 0.016),
        );
    }
}

fn build_ceiling_return_grille(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let rim_h = (h * 0.42).clamp(0.010, h * 0.60);
    let frame_w = (w.min(d) * 0.07).clamp(0.014, 0.032);
    let inner_w = (w - 2.0 * frame_w).max(0.04);
    let inner_d = (d - 2.0 * frame_w).max(0.04);

    // Flush ceiling perimeter bezel rails at top z = h - rim_h..h
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - rim_h * 0.5),
        Vec3::new(w, d, rim_h),
        0.003,
    );
    // Dark recessed filter plenum
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.46),
        Vec3::new(inner_w, inner_d, (h * 0.36).max(0.006)),
    );
    // Side grille rails + 8 parallel intake slats
    let slat_h = (h * 0.34).max(0.007);
    let slat_z = slat_h * 0.5;
    for sx in [-w * 0.5 + frame_w * 0.5, w * 0.5 - frame_w * 0.5] {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, slat_z),
            Vec3::new(frame_w, d, slat_h),
        );
    }
    let slat_count = 8usize;
    let step_y = inner_d / (slat_count as f32 + 1.0);
    let slat_d = (step_y * 0.38).clamp(0.006, 0.016);
    for idx in 1..=slat_count {
        let sy = -inner_d * 0.5 + (idx as f32) * step_y;
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, sy, slat_z),
            Vec3::new(inner_w, slat_d, slat_h),
        );
    }
    // Filter frame quarter-turn latches
    for sx in [-w * 0.38, w * 0.38] {
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(sx, -d * 0.46, slat_z * 0.4),
            Vec3::new(0.014, 0.010, 0.006),
        );
    }
}

fn build_wall_thermostat(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    let plate_w = 0.088_f32.min(w);
    let plate_h = h.clamp(0.075, 0.115);
    let back_d = 0.010_f32.min(d * 0.25);
    let dial_d = 0.012_f32.min(d * 0.20);
    let back_y = d * 0.5 - back_d * 0.5;
    let dial_y = d * 0.5 - back_d - dial_d * 0.5;

    // White squircle wall backplate flush against +Y host wall
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, back_y, h * 0.5),
        Vec3::new(plate_w, back_d, plate_h),
        0.006,
    );
    // Brushed metallic smart-thermostat dial collar
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, dial_y, h * 0.5),
        Vec3::new(plate_w * 0.86, dial_d, plate_h * 0.86),
        0.012,
    );
    // Glossy dark OLED display lens on front
    bag.dark_glass.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, dial_y - dial_d * 0.45, h * 0.5),
        Vec3::new(plate_w * 0.68, 0.004, plate_h * 0.68),
        0.008,
    );
}

fn build_mini_split_indoor(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    bag.accent_mat = trim_material();
    bag.metal_mat = hardware_material();

    let body_d = (d * 0.86).clamp(0.10, d);
    let body_y = d * 0.5 - body_d * 0.5;
    let body_h = (h * 0.84).max(0.12);
    let body_z = h - body_h * 0.5;

    // Sleek beveled indoor evaporator chassis against +Y wall
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, body_y, body_z),
        Vec3::new(w, body_d, body_h),
        0.018,
    );
    // Recessed dark lower air discharge slot
    let front_y = d * 0.5 - body_d;
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, front_y + body_d * 0.16, h * 0.12),
        Vec3::new(
            (w * 0.90).max(0.10),
            (body_d * 0.28).max(0.025),
            (h * 0.16).max(0.02),
        ),
    );
    // Bottom adjustable discharge airflow louver vane
    bag.accent.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, front_y + body_d * 0.08, h * 0.04),
        Vec3::new((w * 0.88).max(0.08), 0.024, 0.012),
        0.003,
    );
    // Top intake vent trim bar + subtle LED display accent strip
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.28, front_y - 0.002, h * 0.42),
        Vec3::new((w * 0.14).clamp(0.04, 0.12), 0.004, 0.018),
    );
}
