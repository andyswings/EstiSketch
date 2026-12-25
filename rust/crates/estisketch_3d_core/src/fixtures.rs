//! Multi-part procedural 3D builders for all 36 non-cabinet plumbing, appliance, and furniture symbols.
//!
//! Local fixture coordinate convention (`origin = fx.loc_m`, `rot_z = fx.rot_z_rad`):
//! - `-Y` faces forward into the room.
//! - `+Y` faces backward toward the host wall.
//! - `-X` / `+X` are left/right; bathtub drain end is at `-X`.

use glam::{Vec2, Vec3};

use crate::materials::{
    appliance_glass_material, chrome_material, concrete_material, countertop_material,
    electrical_panel_material, fabric_linen_material, fixture_material, glass_material,
    hardware_material, light_diffuser_material, porcelain_material, stainless_material,
    trim_material, upholstery_material, vent_grille_material, wood_furniture_material,
};
use crate::mesh::{MaterialDef, MaterialStyle, MeshBuilder, MeshPart, PartFlags};
use crate::scene_ir::{apply_fixture_material_overrides, FixtureIR};
use crate::sinks::{kitchen_sink_specs, push_recessed_basin, push_sink_bowl};

fn is_ceiling_mounted(symbol_type: &str) -> bool {
    matches!(
        symbol_type.to_lowercase().as_str(),
        "recessed_light"
            | "recessed_light_wet"
            | "ceiling_light"
            | "exhaust_fan"
            | "ceiling_fan"
            | "pendant_light"
            | "chandelier"
            | "smoke_detector"
            | "hvac_supply_ceiling"
            | "hvac_return_ceiling"
    )
}

pub(crate) struct PartBag {
    pub(crate) primary: MeshBuilder,
    pub(crate) accent: MeshBuilder,
    pub(crate) metal: MeshBuilder,
    pub(crate) dark_glass: MeshBuilder,
    pub(crate) clear_glass: MeshBuilder,
    pub(crate) soft: MeshBuilder,
    pub(crate) luminous: MeshBuilder,
    pub(crate) primary_mat: MaterialDef,
    pub(crate) accent_mat: MaterialDef,
    pub(crate) metal_mat: MaterialDef,
    pub(crate) soft_mat: MaterialDef,
    pub(crate) luminous_mat: MaterialDef,
}

impl PartBag {
    fn new(fx: &FixtureIR) -> Self {
        Self {
            primary: MeshBuilder::new(),
            accent: MeshBuilder::new(),
            metal: MeshBuilder::new(),
            dark_glass: MeshBuilder::new(),
            clear_glass: MeshBuilder::new(),
            soft: MeshBuilder::new(),
            luminous: MeshBuilder::new(),
            primary_mat: fixture_material(&fx.symbol_type, fx.fill_color),
            accent_mat: trim_material(),
            metal_mat: chrome_material(),
            soft_mat: fabric_linen_material(),
            luminous_mat: light_diffuser_material(),
        }
    }

    fn flush(self, fx: &FixtureIR, parts: &mut Vec<MeshPart>) {
        let flags = PartFlags {
            is_roof_or_ceiling: is_ceiling_mounted(&fx.symbol_type),
            is_wall: false,
        };
        let mut push_slot = |mb: MeshBuilder, sub_part: &str, mut mat: MaterialDef| {
            apply_fixture_material_overrides(fx, sub_part, &mut mat);
            if let Some(p) = mb.into_part(&fx.id, "fixture", &fx.level_id, sub_part, flags, mat) {
                parts.push(p);
            }
        };
        push_slot(self.primary, "Body", self.primary_mat);
        push_slot(self.accent, "Trim", self.accent_mat);
        push_slot(self.metal, "Hardware", self.metal_mat);
        push_slot(self.dark_glass, "DarkGlass", appliance_glass_material());
        push_slot(self.clear_glass, "Glass", glass_material());
        push_slot(self.soft, "Soft", self.soft_mat);
        push_slot(self.luminous, "Diffuser", self.luminous_mat);
    }
}

/// Emit detailed multi-part geometry for any non-cabinet `FixtureIR`.
pub fn emit_procedural_fixture(fx: &FixtureIR, parts: &mut Vec<MeshPart>) {
    let origin = Vec3::new(fx.loc_m[0] as f32, fx.loc_m[1] as f32, fx.loc_m[2] as f32);
    let rot = fx.rot_z_rad as f32;
    let w = (fx.width_m as f32).max(0.05);
    let d = (fx.depth_m as f32).max(0.05);
    let h = (fx.height_m as f32).max(0.02);
    let sym = fx.symbol_type.to_lowercase();

    let mut bag = PartBag::new(fx);
    match sym.as_str() {
        "toilet" => build_toilet(&mut bag, fx, origin, rot, w, d, h),
        "bathtub" => build_bathtub(&mut bag, fx, origin, rot, w, d, h),
        "shower_square" | "shower_corner" => {
            build_shower(&mut bag, origin, rot, w, d, h, sym == "shower_corner")
        }
        "custom_tile_shower" => build_custom_tile_shower(&mut bag, fx, origin, rot, w, d, h),
        "pedestal_sink" => build_pedestal_sink(&mut bag, fx, origin, rot, w, d, h),
        "kitchen_sink_single" | "kitchen_sink_double" | "utility_sink" => {
            build_utility_or_kitchen_sink(&mut bag, origin, rot, w, d, h, &sym)
        }
        "refrigerator" => build_refrigerator(&mut bag, fx, origin, rot, w, d, h),
        "range_stove" => build_range_stove(&mut bag, fx, origin, rot, w, d, h),
        "cooktop" => build_cooktop(&mut bag, origin, rot, w, d, h),
        "wall_oven" => build_wall_oven(&mut bag, fx, origin, rot, w, d, h),
        "dishwasher" => build_dishwasher(&mut bag, fx, origin, rot, w, d, h),
        "range_hood" => build_range_hood(&mut bag, origin, rot, w, d, h),
        "microwave" => build_microwave(&mut bag, origin, rot, w, d, h),
        "washer" | "dryer" => build_laundry(&mut bag, fx, origin, rot, w, d, h, sym == "washer"),
        "water_heater" => build_water_heater(&mut bag, origin, rot, w, d, h),
        "furnace" => build_furnace(&mut bag, origin, rot, w, d, h),
        "air_conditioner" => build_ac_unit(&mut bag, origin, rot, w, d, h),
        "recessed_light" | "recessed_light_wet" => build_recessed_light(
            &mut bag,
            fx,
            origin,
            rot,
            w,
            d,
            h,
            sym == "recessed_light_wet",
        ),
        "ceiling_light" => build_ceiling_light(&mut bag, fx, origin, rot, w, d, h),
        "wall_sconce" => build_wall_sconce(&mut bag, fx, origin, rot, w, d, h),
        "exhaust_fan" => build_exhaust_fan(&mut bag, fx, origin, rot, w, d, h),
        "outlet_duplex"
        | "outlet_gfci"
        | "outlet_quad"
        | "outlet_240v"
        | "outlet_weatherproof"
        | "outlet_floor"
        | "switch_single"
        | "switch_3way"
        | "switch_dimmer"
        | "electrical_panel"
        | "electrical_subpanel"
        | "ceiling_fan"
        | "pendant_light"
        | "chandelier"
        | "exterior_wall_light"
        | "smoke_detector" => {
            crate::electrical_fixtures::build_electrical_or_lighting_fixture(
                &mut bag, fx, &sym, origin, rot, w, d, h,
            );
        }
        "hvac_supply_floor"
        | "hvac_supply_ceiling"
        | "hvac_supply_wall"
        | "hvac_return_wall"
        | "hvac_return_ceiling"
        | "thermostat_wall"
        | "mini_split_indoor" => {
            crate::hvac_fixtures::build_hvac_fixture(&mut bag, fx, &sym, origin, rot, w, d, h);
        }
        "sofa" | "loveseat" | "armchair" => build_seating(&mut bag, fx, origin, rot, w, d, h),
        "coffee_table" | "end_table" | "dining_table" => {
            build_table(&mut bag, fx, origin, rot, w, d, h, sym != "dining_table")
        }
        "tv_console" => build_tv_console(&mut bag, fx, origin, rot, w, d, h),
        "bed_king" | "bed_queen" | "bed_twin" => build_bed(&mut bag, fx, origin, rot, w, d, h),
        "nightstand" | "dresser" => {
            build_casework(&mut bag, fx, origin, rot, w, d, h, sym == "dresser")
        }
        "dining_chair" => build_dining_chair(&mut bag, fx, origin, rot, w, d, h),
        "desk" => build_desk(&mut bag, fx, origin, rot, w, d, h),
        "office_chair" => build_office_chair(&mut bag, fx, origin, rot, w, d, h),
        "bookshelf" => build_bookshelf(&mut bag, fx, origin, rot, w, d, h),
        "floating_vanity" => build_floating_vanity(&mut bag, fx, origin, rot, w, d, h),
        "linen_tower" => build_linen_tower(&mut bag, fx, origin, rot, w, d, h),
        "upper_glass_cabinet" => build_upper_glass_cabinet(&mut bag, fx, origin, rot, w, d, h),
        "island_waterfall" => build_island_waterfall(&mut bag, fx, origin, rot, w, d, h),
        "dining_table_oval" | "conference_table" => {
            build_oval_table(&mut bag, fx, origin, rot, w, d, h)
        }
        "desk_l_shaped" => build_desk_l_shaped(&mut bag, fx, origin, rot, w, d, h),
        "console_table" | "media_credenza" => {
            build_console_or_credenza(&mut bag, fx, origin, rot, w, d, h, sym == "console_table")
        }
        "wall_tv_flat" => build_wall_tv_flat(&mut bag, fx, origin, rot, w, d, h),
        "fireplace_mantel" => build_fireplace_mantel(&mut bag, fx, origin, rot, w, d, h),
        "area_rug_rect" | "area_rug_round" => {
            build_area_rug(&mut bag, fx, origin, rot, w, d, h, sym == "area_rug_round")
        }
        "closet_rod_shelf" => build_closet_rod_shelf(&mut bag, fx, origin, rot, w, d, h),
        "garage_storage_rack" | "workbench" => {
            build_rack_or_bench(&mut bag, fx, origin, rot, w, d, h, sym == "workbench")
        }
        "pool_table" => build_pool_table(&mut bag, fx, origin, rot, w, d, h),
        "filing_cabinet" => build_filing_cabinet(&mut bag, fx, origin, rot, w, d, h),
        _ => {
            bag.primary.push_beveled_box(
                origin,
                rot,
                Vec3::new(0.0, 0.0, h * 0.5),
                Vec3::new(w, d, h),
                0.015,
            );
        }
    }
    bag.flush(fx, parts);
}

fn build_toilet(bag: &mut PartBag, fx: &FixtureIR, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = porcelain_material(fx.fill_color);
    let tank_d = (d * 0.30).clamp(0.16, 0.24);
    let tank_h = h;
    let bowl_h = (h * 0.54).clamp(0.36, 0.43);
    // Tank against back (+Y)
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - tank_d * 0.5, tank_h * 0.5),
        Vec3::new(w * 0.92, tank_d, tank_h),
        0.015,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - tank_d * 0.5, tank_h + 0.012),
        Vec3::new(w * 0.98, tank_d + 0.02, 0.028),
        0.008,
    );
    // Pedestal base & tapered bowl toward front (-Y)
    let bowl_cy = -d * 0.5 + (d - tank_d) * 0.46;
    bag.primary.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, bowl_cy, 0.0),
        [w * 0.30, w * 0.24],
        bowl_h * 0.55,
        14,
    );
    bag.primary.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, bowl_cy, bowl_h * 0.52),
        [w * 0.24, w * 0.44],
        bowl_h * 0.48,
        16,
    );
    bag.accent.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, bowl_cy, bowl_h + 0.002),
        [w * 0.43, w * 0.41],
        0.022,
        16,
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.40, d * 0.5 - tank_d - 0.012, tank_h - 0.06),
        Vec3::new(0.055, 0.016, 0.016),
    );
}

fn build_bathtub(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = porcelain_material(fx.fill_color);
    let rim = 0.075f32;
    let floor_t = 0.07f32;
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, floor_t * 0.5),
        Vec3::new(w, d, floor_t),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 + rim * 0.5, h * 0.5),
        Vec3::new(w, rim, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - rim * 0.5, h * 0.5),
        Vec3::new(w, rim, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + rim * 0.5, 0.0, h * 0.5),
        Vec3::new(rim, d, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - rim * 0.5, 0.0, h * 0.5),
        Vec3::new(rim, d, h),
    );
    // Chrome spout & drain at -X plumbing end
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(-w * 0.5 + rim + 0.09, 0.0, floor_t),
        [0.028, 0.028],
        0.008,
        12,
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + rim + 0.07, 0.0, h + 0.08),
        Vec3::new(0.14, 0.032, 0.032),
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(-w * 0.5 + rim * 0.5, -0.09, h + 0.02),
        [0.022, 0.022],
        0.04,
        10,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(-w * 0.5 + rim * 0.5, 0.09, h + 0.02),
        [0.022, 0.022],
        0.04,
        10,
    );
}

fn build_shower(
    bag: &mut PartBag,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    is_corner: bool,
) {
    bag.primary_mat = porcelain_material(None);
    let curb = 0.11f32;
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, curb * 0.5),
        Vec3::new(w, d, curb),
        0.008,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, curb),
        [0.038, 0.038],
        0.006,
        12,
    );

    // Corner mullions + translucent shower glass walls
    let glass_h = (h - curb).max(1.2);
    let cz = curb + glass_h * 0.5;
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + 0.018, -d * 0.5 + 0.018, cz),
        Vec3::new(0.036, 0.036, glass_h),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - 0.018, -d * 0.5 + 0.018, cz),
        Vec3::new(0.036, 0.036, glass_h),
    );
    bag.clear_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 + 0.016, cz),
        Vec3::new(w - 0.04, 0.012, glass_h),
    );
    if is_corner {
        bag.clear_glass.push_oriented_box(
            origin,
            rot,
            Vec3::new(w * 0.5 - 0.016, 0.0, cz),
            Vec3::new(0.012, d - 0.04, glass_h),
        );
    }
    // Shower arm & head near back (+Y)
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.10, h - 0.12),
        Vec3::new(0.025, 0.18, 0.025),
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.18, h - 0.16),
        [0.06, 0.03],
        0.035,
        12,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.03, 1.10),
        [0.045, 0.045],
        0.03,
        12,
    );
}

fn shower_wall_tile_color(tile_type: &str) -> [f32; 4] {
    match tile_type {
        "ceramic" => [0.92, 0.91, 0.89, 1.0],
        "natural_stone" => [0.78, 0.74, 0.68, 1.0],
        "glass_mosaic" => [0.72, 0.84, 0.88, 1.0],
        _ => [0.89, 0.90, 0.90, 1.0], // porcelain
    }
}

fn shower_floor_tile_color(tile_type: &str) -> [f32; 4] {
    match tile_type {
        "pebble_stone" => [0.64, 0.62, 0.58, 1.0],
        "ceramic_mosaic" => [0.84, 0.83, 0.80, 1.0],
        _ => [0.76, 0.78, 0.79, 1.0], // mosaic_porcelain
    }
}

fn build_custom_tile_shower(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    let specs = fx.shower_specs.clone().unwrap_or_default();
    let tiled_walls = specs.tiled_walls.clamp(1, 3);
    let tile_h = (specs.tile_height_m as f32).clamp(0.9, h.max(0.9));
    let wall_t = 0.032f32;
    let is_curbed = specs.curb_type != "curbless";
    let pan_h = if is_curbed { 0.045f32 } else { 0.018f32 };
    let curb_h = if is_curbed { 0.115f32 } else { 0.022f32 };
    let curb_w = 0.095f32;

    bag.primary_mat = MaterialDef {
        name: "WallTile".to_string(),
        base_color: shower_wall_tile_color(&specs.wall_tile_type),
        roughness: if specs.wall_tile_type == "glass_mosaic" {
            0.18
        } else {
            0.35
        },
        metallic: 0.0,
        style: MaterialStyle::Tile,
        pattern_scale: 1.4,
        ..MaterialDef::default()
    };
    bag.accent_mat = MaterialDef {
        name: "FloorTile".to_string(),
        base_color: shower_floor_tile_color(&specs.floor_tile_type),
        roughness: 0.40,
        metallic: 0.0,
        style: MaterialStyle::Tile,
        pattern_scale: 3.2,
        ..MaterialDef::default()
    };

    // Floor pan (Trim slot)
    bag.accent.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, pan_h * 0.5),
        Vec3::new(w, d, pan_h),
    );
    // Raised curb or curbless threshold strip along open edge(s)
    if is_curbed {
        bag.accent.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 + curb_w * 0.5, curb_h * 0.5),
            Vec3::new(w, curb_w, curb_h),
            0.008,
        );
        if tiled_walls <= 2 {
            bag.accent.push_beveled_box(
                origin,
                rot,
                Vec3::new(w * 0.5 - curb_w * 0.5, 0.0, curb_h * 0.5),
                Vec3::new(curb_w, d, curb_h),
                0.008,
            );
        }
        if tiled_walls <= 1 {
            bag.accent.push_beveled_box(
                origin,
                rot,
                Vec3::new(-w * 0.5 + curb_w * 0.5, 0.0, curb_h * 0.5),
                Vec3::new(curb_w, d, curb_h),
                0.008,
            );
        }
    } else {
        bag.accent.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 + 0.02, pan_h * 0.5 + 0.002),
            Vec3::new(w, 0.04, pan_h + 0.004),
        );
    }

    // Tiled back wall (+Y), left (-X when >=2), right (+X when >=3) (Body slot)
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - wall_t * 0.5, tile_h * 0.5),
        Vec3::new(w, wall_t, tile_h),
    );
    if tiled_walls >= 2 {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(-w * 0.5 + wall_t * 0.5, 0.0, tile_h * 0.5),
            Vec3::new(wall_t, d, tile_h),
        );
    }
    if tiled_walls >= 3 {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(w * 0.5 - wall_t * 0.5, 0.0, tile_h * 0.5),
            Vec3::new(wall_t, d, tile_h),
        );
    }
    if specs.tile_ceiling {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, tile_h - wall_t * 0.5),
            Vec3::new(w, d, wall_t),
        );
    }

    // Recessed niche surround frame(s) on back wall (+Y)
    let niches = specs.niche_count.min(4) as usize;
    if niches > 0 {
        let niche_w = (w * 0.45 / niches as f32).clamp(0.24, 0.46);
        let niche_h = 0.34f32.min((tile_h - 0.25).max(0.20));
        let gap = 0.10f32;
        let total = niche_w * niches as f32 + gap * (niches.saturating_sub(1)) as f32;
        let z_min = niche_h * 0.5 + 0.15;
        let z_max = (tile_h - niche_h * 0.5 - 0.10).max(z_min);
        let z_mid = (tile_h * 0.58).clamp(z_min, z_max);
        let frame_y = d * 0.5 - wall_t - 0.012;
        for i in 0..niches {
            let cx = -total * 0.5 + niche_w * 0.5 + i as f32 * (niche_w + gap);
            bag.accent.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx, frame_y, z_mid - niche_h * 0.5),
                Vec3::new(niche_w, 0.03, 0.024),
            );
            bag.accent.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx, frame_y, z_mid + niche_h * 0.5),
                Vec3::new(niche_w, 0.03, 0.024),
            );
            bag.primary.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx - niche_w * 0.5, frame_y, z_mid),
                Vec3::new(0.024, 0.028, niche_h),
            );
            bag.primary.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx + niche_w * 0.5, frame_y, z_mid),
                Vec3::new(0.024, 0.028, niche_h),
            );
        }
    }

    // Optional built-in tiled bench on left end (-X)
    if specs.has_bench {
        let bench_w = if specs.bench_width_m > 0.05 {
            (specs.bench_width_m as f32).min(w * 0.45)
        } else {
            (0.40f32).min(w * 0.35)
        };
        let bench_d = (d - wall_t - curb_w).max(0.45);
        let bench_h = 0.46f32;
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(-w * 0.5 + wall_t + bench_w * 0.5, 0.0, bench_h * 0.5),
            Vec3::new(bench_w, bench_d, bench_h),
        );
        bag.accent.push_beveled_box(
            origin,
            rot,
            Vec3::new(-w * 0.5 + wall_t + bench_w * 0.5, 0.0, bench_h + 0.015),
            Vec3::new(bench_w + 0.02, bench_d + 0.02, 0.03),
            0.005,
        );
    }

    // Drain hardware (Hardware slot)
    if specs.drain_type == "linear" {
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, d * 0.5 - wall_t - 0.09, pan_h + 0.004),
            Vec3::new((w - 0.16).max(0.35), 0.05, 0.008),
        );
    } else {
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, 0.0, pan_h + 0.002),
            [0.05, 0.05],
            0.006,
            12,
        );
    }

    // Glass enclosure panels & clips/handle
    let glass_base = if is_curbed { curb_h } else { pan_h };
    let glass_h = (tile_h - glass_base - 0.05).max(1.4);
    let glass_cz = glass_base + glass_h * 0.5;
    if specs.glass_enclosure != "none" {
        match specs.glass_enclosure.as_str() {
            "fixed_panel" => {
                let pw = (w * 0.55).max(0.5);
                let px = -w * 0.5 + pw * 0.5 + 0.02;
                bag.clear_glass.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(px, -d * 0.5 + 0.022, glass_cz),
                    Vec3::new(pw, 0.012, glass_h),
                );
            }
            "sliding_bypass" => {
                let pw = w * 0.52;
                bag.clear_glass.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(-w * 0.5 + pw * 0.5 + 0.01, -d * 0.5 + 0.018, glass_cz),
                    Vec3::new(pw, 0.012, glass_h),
                );
                bag.clear_glass.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(w * 0.5 - pw * 0.5 - 0.01, -d * 0.5 + 0.042, glass_cz),
                    Vec3::new(pw, 0.012, glass_h),
                );
                bag.metal.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(0.0, -d * 0.5 + 0.03, glass_base + glass_h - 0.02),
                    Vec3::new(w - 0.04, 0.045, 0.04),
                );
            }
            _ => {
                // frameless_hinged
                bag.clear_glass.push_oriented_box(
                    origin,
                    rot,
                    Vec3::new(0.0, -d * 0.5 + 0.024, glass_cz),
                    Vec3::new(w - 0.04, 0.012, glass_h),
                );
                // Vertical pull handle
                bag.metal.push_cylinder(
                    origin,
                    rot,
                    Vec3::new(w * 0.12, -d * 0.5 - 0.025, glass_base + 1.0),
                    [0.010, 0.010],
                    0.26,
                    10,
                );
            }
        }
        if tiled_walls == 2 {
            bag.clear_glass.push_oriented_box(
                origin,
                rot,
                Vec3::new(w * 0.5 - 0.024, 0.0, glass_cz),
                Vec3::new(0.012, d - 0.04, glass_h),
            );
        }
    }

    // Shower arm, rain head & mixing valve on plumbing wall (+Y)
    let arm_z = (tile_h - 0.14).max(1.85);
    let head_x = if tiled_walls >= 3 {
        w * 0.5 - 0.28
    } else {
        0.0
    };
    let head_y = d * 0.5 - wall_t - 0.10;
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(head_x, head_y, arm_z),
        Vec3::new(0.024, 0.20, 0.024),
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(head_x, head_y - 0.09, arm_z - 0.03),
        [0.08, 0.04],
        0.025,
        14,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(head_x, d * 0.5 - wall_t - 0.02, 1.15),
        [0.06, 0.06],
        0.025,
        14,
    );
}

fn build_pedestal_sink(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = porcelain_material(fx.fill_color);
    let ped_h = (h - 0.16).max(0.40);
    bag.primary.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.02, 0.0),
        [w * 0.24, w * 0.17],
        ped_h,
        14,
    );
    let floor = push_recessed_basin(
        &mut bag.primary,
        Vec3::new(origin.x, origin.y, origin.z),
        rot,
        w,
        d,
        h - 0.16,
        h,
        0.06,
        0.05,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, -0.01, floor.z),
        [0.028, 0.028],
        0.005,
        12,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.03, h),
        [0.018, 0.015],
        0.14,
        12,
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.07, h + 0.13),
        Vec3::new(0.022, 0.08, 0.022),
    );
}

fn build_utility_or_kitchen_sink(
    bag: &mut PartBag,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    sym: &str,
) {
    let is_util = sym == "utility_sink";
    bag.primary_mat = if is_util {
        porcelain_material(None)
    } else {
        stainless_material(None)
    };
    if is_util {
        let leg_h = (h - 0.28).max(0.25);
        for sx in [-w * 0.42, w * 0.42] {
            for sy in [-d * 0.40, d * 0.40] {
                bag.metal.push_cylinder(
                    origin,
                    rot,
                    Vec3::new(sx, sy, 0.0),
                    [0.018, 0.018],
                    leg_h,
                    8,
                );
            }
        }
        let floor =
            push_recessed_basin(&mut bag.primary, origin, rot, w, d, h - 0.28, h, 0.04, 0.04);
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, -0.01, floor.z),
            [0.032, 0.032],
            0.005,
            12,
        );
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, d * 0.5 - 0.02, h),
            [0.018, 0.015],
            0.20,
            12,
        );
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, d * 0.5 - 0.07, h + 0.19),
            Vec3::new(0.024, 0.10, 0.024),
        );
        return;
    }

    // Drop-in kitchen sink: origin sits on the countertop surface, bowls hang below it.
    for spec in kitchen_sink_specs(sym, w, d, h) {
        let floor = push_sink_bowl(
            &mut bag.primary,
            origin,
            rot,
            Vec2::new(spec.lx, spec.ly),
            0.0,
            spec.w,
            spec.d,
            spec.depth,
        );
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(floor.x, floor.y, floor.z),
            [0.032, 0.032],
            0.006,
            12,
        );
    }
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.06, 0.0),
        [0.018, 0.015],
        0.20,
        12,
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.11, 0.19),
        Vec3::new(0.024, 0.12, 0.024),
    );
}

fn build_refrigerator(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = stainless_material(fx.fill_color);
    bag.metal_mat = chrome_material();
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.03, h * 0.5),
        Vec3::new(w, d - 0.06, h),
        0.008,
    );
    let fy = -d * 0.5 + 0.025;
    let fz_h = h * 0.30;
    let top_h = h - fz_h - 0.025;
    let top_cz = fz_h + 0.02 + top_h * 0.5;
    // Lower freezer drawer + French doors
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, fy, fz_h * 0.5 + 0.01),
        Vec3::new(w - 0.015, 0.05, fz_h - 0.015),
        0.005,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(-w * 0.25, fy, top_cz),
        Vec3::new(w * 0.485, 0.05, top_h),
        0.005,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(w * 0.25, fy, top_cz),
        Vec3::new(w * 0.485, 0.05, top_h),
        0.005,
    );
    // Dispenser recess + vertical/horizontal chrome handles
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.25, fy - 0.022, top_cz + 0.05),
        Vec3::new(0.18, 0.012, 0.30),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(-0.04, fy - 0.045, top_cz),
        Vec3::new(0.018, 0.028, top_h * 0.55),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.04, fy - 0.045, top_cz),
        Vec3::new(0.018, 0.028, top_h * 0.55),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, fy - 0.045, fz_h - 0.07),
        Vec3::new(w * 0.65, 0.028, 0.018),
    );
}

fn build_range_stove(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = stainless_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h),
    );
    // Rear backsplash control hood + knobs
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.04, h + 0.08),
        Vec3::new(w, 0.08, 0.16),
    );
    for i in 0..4 {
        let kx = -w * 0.34 + (i as f32) * (w * 0.22);
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(kx, -d * 0.5 - 0.015, h - 0.06),
            [0.018, 0.018],
            0.02,
            10,
        );
    }
    // Dark cooktop surface + 4 burner grates
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -0.02, h + 0.004),
        Vec3::new(w - 0.04, d - 0.10, 0.012),
    );
    for bx in [-w * 0.23, w * 0.23] {
        for by in [-d * 0.20, d * 0.14] {
            bag.metal.push_cylinder(
                origin,
                rot,
                Vec3::new(bx, by, h + 0.010),
                [0.08, 0.07],
                0.016,
                12,
            );
        }
    }
    // Oven glass window & handle at front (-Y)
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 - 0.006, h * 0.52),
        Vec3::new(w * 0.72, 0.016, h * 0.36),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 - 0.036, h * 0.76),
        Vec3::new(w * 0.78, 0.025, 0.022),
    );
}

fn build_cooktop(bag: &mut PartBag, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.dark_glass.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h.max(0.04)),
        0.008,
    );
    for bx in [-w * 0.26, w * 0.26] {
        for by in [-d * 0.22, d * 0.20] {
            bag.metal.push_cylinder(
                origin,
                rot,
                Vec3::new(bx, by, h.max(0.04)),
                [0.085, 0.075],
                0.012,
                14,
            );
        }
    }
}

fn build_wall_oven(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = stainless_material(fx.fill_color);
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h),
    );
    for oz in [h * 0.30, h * 0.70] {
        bag.dark_glass.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 - 0.006, oz),
            Vec3::new(w * 0.76, 0.016, h * 0.26),
        );
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 - 0.032, oz + h * 0.14),
            Vec3::new(w * 0.80, 0.022, 0.018),
        );
    }
}

fn build_dishwasher(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = stainless_material(fx.fill_color);
    let body_h = (h - 0.038).max(0.50);
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, body_h * 0.5),
        Vec3::new(w, d, body_h),
    );
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 - 0.006, body_h - 0.045),
        Vec3::new(w - 0.02, 0.014, 0.05),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 - 0.030, body_h - 0.12),
        Vec3::new(w * 0.76, 0.022, 0.018),
    );
}

fn build_range_hood(bag: &mut PartBag, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = stainless_material(None);
    let canopy_h = h * 0.36;
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, canopy_h * 0.5),
        Vec3::new(w, d, canopy_h),
        canopy_h * 0.22,
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.18, canopy_h + (h - canopy_h) * 0.5),
        Vec3::new(w * 0.38, d * 0.52, h - canopy_h),
    );
}

fn build_microwave(bag: &mut PartBag, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = stainless_material(None);
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h),
        0.008,
    );
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.10, -d * 0.5 - 0.006, h * 0.5),
        Vec3::new(w * 0.66, 0.012, h * 0.72),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.25, -d * 0.5 - 0.024, h * 0.5),
        Vec3::new(0.016, 0.022, h * 0.55),
    );
}

#[allow(clippy::too_many_arguments)]
fn build_laundry(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    is_washer: bool,
) {
    bag.primary_mat = porcelain_material(fx.fill_color);
    let body_h = h * 0.90;
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, body_h * 0.5),
        Vec3::new(w, d, body_h),
        0.010,
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.06, body_h + h * 0.05),
        Vec3::new(w, 0.12, h * 0.10),
    );
    bag.dark_glass.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 + 0.01, h * 0.48),
        [w * 0.28, w * 0.28],
        0.02,
        16,
    );
    if is_washer {
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5, h * 0.48),
            [w * 0.31, w * 0.31],
            0.015,
            16,
        );
    } else {
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(w * 0.22, -d * 0.5 - 0.01, h * 0.50),
            Vec3::new(0.025, 0.018, 0.12),
        );
    }
}

fn build_water_heater(bag: &mut PartBag, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = stainless_material(Some([0.78, 0.80, 0.82]));
    let r = (w.min(d) * 0.46).max(0.18);
    bag.primary
        .push_cylinder(origin, rot, Vec3::ZERO, [r, r], h * 0.90, 18);
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.90),
        [r * 0.22, r * 0.18],
        h * 0.10,
        12,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(-r * 0.45, 0.0, h * 0.90),
        [0.016, 0.016],
        0.12,
        8,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(r * 0.45, 0.0, h * 0.90),
        [0.016, 0.016],
        0.12,
        8,
    );
}

fn build_furnace(bag: &mut PartBag, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = stainless_material(Some([0.55, 0.58, 0.62]));
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.42),
        Vec3::new(w, d, h * 0.84),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.92),
        Vec3::new(w * 0.78, d * 0.78, h * 0.16),
    );
    for lz in [0.18, 0.26, 0.34] {
        bag.dark_glass.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 - 0.005, h * lz),
            Vec3::new(w * 0.72, 0.01, 0.025),
        );
    }
}

fn build_ac_unit(bag: &mut PartBag, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = concrete_material();
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h),
        0.015,
    );
    bag.dark_glass.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h),
        [w * 0.34, w * 0.34],
        0.016,
        18,
    );
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h + 0.016),
        [w * 0.10, w * 0.08],
        0.018,
        12,
    );
}

fn build_seating(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = upholstery_material(fx.fill_color);
    bag.accent_mat = wood_furniture_material(None);
    let leg_h = 0.12f32;
    for sx in [-w * 0.44, w * 0.44] {
        for sy in [-d * 0.40, d * 0.40] {
            bag.accent.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, sy, 0.0),
                [0.022, 0.014],
                leg_h,
                8,
            );
        }
    }
    let seat_h = 0.24f32;
    let arm_w = (w * 0.11).clamp(0.10, 0.18);
    let back_d = (d * 0.20).clamp(0.14, 0.24);
    // Base deck + armrests + backrest (+Y)
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, leg_h + 0.08),
        Vec3::new(w, d, 0.16),
        0.015,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + arm_w * 0.5, 0.0, leg_h + seat_h * 1.15),
        Vec3::new(arm_w, d, h * 0.56),
        0.025,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - arm_w * 0.5, 0.0, leg_h + seat_h * 1.15),
        Vec3::new(arm_w, d, h * 0.56),
        0.025,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - back_d * 0.5, leg_h + (h - leg_h) * 0.5),
        Vec3::new(w, back_d, h - leg_h),
        0.025,
    );

    // Individual seat & back cushions
    let inner_w = (w - 2.0 * arm_w - 0.02).max(0.30);
    let cushions = if w > 1.75 {
        3
    } else if w > 1.15 {
        2
    } else {
        1
    };
    let cw = inner_w / (cushions as f32);
    for c in 0..cushions {
        let cx = -inner_w * 0.5 + (c as f32 + 0.5) * cw;
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(cx, -back_d * 0.35, leg_h + 0.21),
            Vec3::new(cw - 0.02, d - back_d - 0.02, 0.14),
            0.025,
        );
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(cx, d * 0.5 - back_d - 0.09, h - 0.20),
            Vec3::new(cw - 0.03, 0.16, 0.36),
            0.025,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn build_table(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    has_shelf: bool,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    let top_t = 0.038f32;
    let leg_h = (h - top_t).max(0.20);
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - top_t * 0.5),
        Vec3::new(w, d, top_t),
        0.008,
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - top_t - 0.035),
        Vec3::new(w * 0.88, d * 0.84, 0.06),
    );
    for sx in [-w * 0.42, w * 0.42] {
        for sy in [-d * 0.40, d * 0.40] {
            bag.primary.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, sy, 0.0),
                [0.024, 0.034],
                leg_h,
                8,
            );
        }
    }
    if has_shelf {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h * 0.26),
            Vec3::new(w * 0.84, d * 0.80, 0.024),
        );
    }
}

fn build_tv_console(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    let leg_h = 0.12f32;
    let cab_h = (h - leg_h).max(0.30);
    for sx in [-w * 0.44, w * 0.44] {
        for sy in [-d * 0.38, d * 0.38] {
            bag.metal.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, sy, 0.0),
                [0.018, 0.018],
                leg_h,
                8,
            );
        }
    }
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, leg_h + cab_h * 0.5),
        Vec3::new(w, d, cab_h),
        0.01,
    );
    // Flat-screen TV mounted toward rear (+Y)
    let tv_w = (w * 0.78).max(0.65);
    let tv_h = tv_w * 0.56;
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.14, h + 0.08),
        Vec3::new(0.08, 0.04, 0.16),
    );
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.14, h + 0.01),
        Vec3::new(0.35, 0.18, 0.02),
    );
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.14, h + 0.10 + tv_h * 0.5),
        Vec3::new(tv_w, 0.032, tv_h),
    );
}

fn build_bed(bag: &mut PartBag, fx: &FixtureIR, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    let frame_z = 0.14f32;
    let matt_h = 0.24f32;
    let hb_h = (h * 1.65).max(1.05);
    for sx in [-w * 0.45, w * 0.45] {
        for sy in [-d * 0.45, d * 0.45] {
            bag.primary.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, sy, 0.0),
                [0.03, 0.035],
                frame_z,
                8,
            );
        }
    }
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, frame_z + 0.09),
        Vec3::new(w, d, 0.18),
        0.01,
    );
    // Tall paneled headboard at +Y back
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.04, hb_h * 0.5),
        Vec3::new(w + 0.04, 0.08, hb_h),
        0.015,
    );
    // Mattress + duvet + pillows
    bag.soft.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -0.02, frame_z + 0.18 + matt_h * 0.5),
        Vec3::new(w - 0.06, d - 0.10, matt_h),
        0.03,
    );
    bag.accent_mat = upholstery_material(Some([0.78, 0.80, 0.83]));
    bag.accent.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.12, frame_z + 0.18 + matt_h + 0.025),
        Vec3::new(w - 0.02, d * 0.68, 0.055),
        0.02,
    );
    let pillows = if w > 1.25 { 2 } else { 1 };
    let pw = (w - 0.24) / (pillows as f32);
    for p in 0..pillows {
        let px = -(w - 0.24) * 0.5 + (p as f32 + 0.5) * pw;
        bag.soft.push_beveled_box(
            origin,
            rot,
            Vec3::new(px, d * 0.5 - 0.28, frame_z + 0.18 + matt_h + 0.055),
            Vec3::new(pw - 0.06, 0.34, 0.11),
            0.03,
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn build_casework(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    is_dresser: bool,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    let leg_h = 0.08f32;
    let cab_h = (h - leg_h).max(0.24);
    for sx in [-w * 0.42, w * 0.42] {
        for sy in [-d * 0.38, d * 0.38] {
            bag.primary
                .push_cylinder(origin, rot, Vec3::new(sx, sy, 0.0), [0.02, 0.025], leg_h, 8);
        }
    }
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, leg_h + cab_h * 0.5),
        Vec3::new(w, d, cab_h),
        0.01,
    );
    let cols = if is_dresser && w > 0.90 { 2 } else { 1 };
    let rows = if is_dresser { 3 } else { 2 };
    let cw = (w - 0.04) / (cols as f32);
    let rh = (cab_h - 0.04) / (rows as f32);
    for c in 0..cols {
        let cx = -(w - 0.04) * 0.5 + (c as f32 + 0.5) * cw;
        for r in 0..rows {
            let cz = leg_h + 0.02 + (r as f32 + 0.5) * rh;
            bag.primary.push_beveled_box(
                origin,
                rot,
                Vec3::new(cx, -d * 0.5 - 0.008, cz),
                Vec3::new(cw - 0.02, 0.018, rh - 0.016),
                0.004,
            );
            bag.metal.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx, -d * 0.5 - 0.024, cz),
                Vec3::new(cw * 0.30, 0.016, 0.014),
            );
        }
    }
}

fn build_dining_chair(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.soft_mat = upholstery_material(Some([0.74, 0.72, 0.68]));
    let seat_z = 0.45f32;
    for sx in [-w * 0.40, w * 0.40] {
        for sy in [-d * 0.38, d * 0.38] {
            let lh = if sy > 0.0 { h } else { seat_z };
            bag.primary
                .push_cylinder(origin, rot, Vec3::new(sx, sy, 0.0), [0.018, 0.022], lh, 8);
        }
    }
    bag.soft.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, seat_z),
        Vec3::new(w * 0.92, d * 0.90, 0.06),
        0.015,
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.38, h - 0.14),
        Vec3::new(w * 0.84, 0.03, 0.22),
    );
}

fn build_desk(bag: &mut PartBag, fx: &FixtureIR, origin: Vec3, rot: f32, w: f32, d: f32, h: f32) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - 0.02),
        Vec3::new(w, d, 0.04),
        0.008,
    );
    // Left side panel + right 3-drawer pedestal
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + 0.02, 0.0, (h - 0.04) * 0.5),
        Vec3::new(0.04, d - 0.04, h - 0.04),
    );
    let ped_w = (w * 0.28).clamp(0.32, 0.45);
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - ped_w * 0.5, 0.0, (h - 0.04) * 0.5),
        Vec3::new(ped_w, d - 0.02, h - 0.04),
    );
    for r in 0..3 {
        let dz = 0.12 + (r as f32) * ((h - 0.16) / 3.0);
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(w * 0.5 - ped_w * 0.5, -d * 0.5 - 0.01, dz),
            Vec3::new(ped_w * 0.45, 0.016, 0.014),
        );
    }
}

fn build_office_chair(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = upholstery_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    let seat_z = 0.46f32;
    // 5-star base + gas lift cylinder
    for i in 0..5 {
        let ang = (i as f32) * std::f32::consts::TAU / 5.0;
        let lx = (w * 0.24) * ang.cos();
        let ly = (d * 0.24) * ang.sin();
        bag.metal.push_oriented_box(
            origin,
            rot + ang,
            Vec3::new(lx * 0.5, ly * 0.5, 0.05),
            Vec3::new(w * 0.46, 0.036, 0.036),
        );
    }
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, 0.05),
        [0.026, 0.026],
        seat_z - 0.05,
        10,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, seat_z),
        Vec3::new(w * 0.80, d * 0.80, 0.09),
        0.02,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.34, seat_z + (h - seat_z) * 0.5),
        Vec3::new(w * 0.72, 0.08, h - seat_z),
        0.02,
    );
    for sx in [-w * 0.40, w * 0.40] {
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, seat_z + 0.16),
            Vec3::new(0.04, d * 0.52, 0.03),
        );
    }
}

fn build_bookshelf(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.accent_mat = upholstery_material(Some([0.44, 0.52, 0.62]));
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + 0.015, 0.0, h * 0.5),
        Vec3::new(0.03, d, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - 0.015, 0.0, h * 0.5),
        Vec3::new(0.03, d, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.01, h * 0.5),
        Vec3::new(w, 0.02, h),
    );
    let shelves = 5;
    for s in 0..=shelves {
        let sz = 0.06 + (s as f32) * ((h - 0.09) / shelves as f32);
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, sz),
            Vec3::new(w - 0.04, d - 0.02, 0.028),
        );
        if s < shelves - 1 {
            let bw = (w * 0.42).max(0.18);
            let xoff = if s % 2 == 0 { -w * 0.16 } else { w * 0.14 };
            bag.accent.push_oriented_box(
                origin,
                rot,
                Vec3::new(xoff, -0.02, sz + 0.13),
                Vec3::new(bw, d * 0.68, 0.22),
            );
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn build_recessed_light(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    is_wet: bool,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let outer_r = 0.5 * w.min(d);
    let trim_t = (h * 0.30).clamp(0.008, h * 0.45);
    // Flush ceiling trim ring
    bag.primary.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - trim_t),
        [outer_r, outer_r],
        trim_t,
        20,
    );
    // Recessed baffle housing
    bag.accent.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.28),
        [outer_r * 0.72, outer_r * 0.80],
        (h * 0.72).max(0.006),
        18,
    );
    if is_wet {
        // Waterproof chrome gasket bezel + domed frosted lens
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h * 0.22),
            [outer_r * 0.82, outer_r * 0.86],
            (h * 0.48).max(0.006),
            20,
        );
        bag.luminous.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, 0.0, 0.0),
            [outer_r * 0.64, outer_r * 0.76],
            (h * 0.42).max(0.006),
            18,
        );
    } else {
        // Recessed warm-white diffuser disk
        bag.luminous.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h * 0.14),
            [outer_r * 0.72, outer_r * 0.72],
            (h * 0.24).max(0.006),
            18,
        );
    }
}

fn build_ceiling_light(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = if fx.fill_color.is_some() {
        vent_grille_material(fx.fill_color)
    } else {
        hardware_material()
    };
    let outer_r = 0.5 * w.min(d);
    let canopy_t = (h * 0.22).clamp(0.012, h * 0.35);
    // Brushed metal ceiling canopy
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - canopy_t),
        [outer_r * 0.92, outer_r * 0.96],
        canopy_t,
        20,
    );
    // Two-tier frosted glass drum / dome diffuser
    let upper_h = (h * 0.46).max(0.012);
    let lower_h = (h - canopy_t - upper_h - h * 0.12).max(0.010);
    bag.luminous.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - canopy_t - upper_h),
        [outer_r * 0.84, outer_r * 0.90],
        upper_h,
        20,
    );
    bag.luminous.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.12),
        [outer_r * 0.52, outer_r * 0.82],
        lower_h,
        20,
    );
    // Bottom finial cap
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, 0.0, 0.0),
        [outer_r * 0.12, outer_r * 0.18],
        (h * 0.14).max(0.008),
        12,
    );
}

fn build_wall_sconce(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = if fx.fill_color.is_some() {
        vent_grille_material(fx.fill_color)
    } else {
        hardware_material()
    };
    let plate_d = (d * 0.16).clamp(0.012, 0.032);
    // Wall backplate flush against +Y host wall
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - plate_d * 0.5, h * 0.5),
        Vec3::new((w * 0.72).max(0.04), plate_d, (h * 0.56).max(0.04)),
        0.004,
    );
    // Forward stem arm toward -Y
    let shade_y = -d * 0.12;
    let arm_len = ((d * 0.5 - plate_d) - shade_y).max(0.02);
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, shade_y + arm_len * 0.5, h * 0.34),
        Vec3::new(
            (w * 0.12).clamp(0.016, 0.032),
            arm_len,
            (h * 0.10).clamp(0.014, 0.028),
        ),
    );
    // Frosted glass shade & lower socket collar
    let shade_r = (w * 0.26).min(d * 0.34).max(0.03);
    bag.metal.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, shade_y, h * 0.08),
        [shade_r * 0.55, shade_r * 0.65],
        (h * 0.14).max(0.010),
        16,
    );
    bag.luminous.push_cylinder(
        origin,
        rot,
        Vec3::new(0.0, shade_y, h * 0.18),
        [shade_r * 0.85, shade_r],
        (h * 0.76).max(0.03),
        18,
    );
}

fn build_exhaust_fan(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = vent_grille_material(fx.fill_color);
    let rim_t = (h * 0.42).clamp(0.010, h * 0.55);
    // Flush square ceiling housing bezel
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - rim_t * 0.5),
        Vec3::new(w, d, rim_t),
        0.004,
    );
    // Recessed dark plenum interior behind louver slats
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.54),
        Vec3::new(
            (w - 0.036).max(0.03),
            (d - 0.036).max(0.03),
            (h * 0.36).max(0.008),
        ),
    );
    // Perimeter grille frame strips + 6 intake louver slats
    let frame_w = (w.min(d) * 0.08).clamp(0.012, 0.028);
    let slat_h = (h * 0.32).max(0.008);
    let slat_z = h * 0.24;
    for sx in [-w * 0.5 + frame_w * 0.5, w * 0.5 - frame_w * 0.5] {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, slat_z),
            Vec3::new(frame_w, d, slat_h),
        );
    }
    let inner_w = (w - 2.0 * frame_w).max(0.03);
    let inner_d = (d - 2.0 * frame_w).max(0.03);
    let slat_count = 6usize;
    let step = inner_d / (slat_count as f32 + 1.0);
    let slat_d = (step * 0.42).clamp(0.006, 0.016);
    for i in 1..=slat_count {
        let sy = -inner_d * 0.5 + (i as f32) * step;
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, sy, slat_z),
            Vec3::new(inner_w, slat_d, slat_h),
        );
    }
}

fn build_floating_vanity(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.accent_mat = countertop_material(&fx.countertop_material, fx.countertop_color);
    bag.soft_mat = porcelain_material(None);
    let ct_t = fx.countertop_thickness_m.max(0.025) as f32;
    let body_h = (h - ct_t).max(0.20);
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, body_h * 0.5),
        Vec3::new(w, d, body_h),
        0.008,
    );
    bag.accent.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -0.01, body_h + ct_t * 0.5),
        Vec3::new(w + 0.02, d + 0.02, ct_t),
        0.005,
    );
    let cols = if w > 1.15 { 2 } else { 1 };
    let dw = (w - 0.04) / (cols as f32);
    for c in 0..cols {
        let cx = -w * 0.5 + 0.02 + (c as f32 + 0.5) * dw;
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(cx, -d * 0.5 - 0.014, body_h * 0.65),
            Vec3::new((dw * 0.42).min(0.24), 0.016, 0.014),
        );
        push_sink_bowl(
            &mut bag.soft,
            origin,
            rot,
            Vec2::new(cx, 0.0),
            body_h + ct_t,
            (dw * 0.55).clamp(0.32, 0.48),
            (d * 0.56).clamp(0.24, 0.36),
            0.12,
        );
        bag.metal.push_cylinder(
            origin,
            rot,
            Vec3::new(cx, d * 0.30, body_h + ct_t),
            [0.016, 0.012],
            0.15,
            12,
        );
    }
}

fn build_linen_tower(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h),
        0.008,
    );
    for row in 0..3 {
        let rz = 0.25 + (row as f32) * (h * 0.28);
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 - 0.01, rz),
            Vec3::new(w - 0.03, 0.018, h * 0.24),
            0.004,
        );
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(w * 0.28, -d * 0.5 - 0.025, rz),
            Vec3::new(0.016, 0.016, 0.11),
        );
    }
}

fn build_upper_glass_cabinet(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = fixture_material(&fx.symbol_type, fx.fill_color);
    bag.metal_mat = hardware_material();
    // Side/back/top/bottom carcass walls
    let side_t = 0.022f32;
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + side_t * 0.5, 0.0, h * 0.5),
        Vec3::new(side_t, d, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - side_t * 0.5, 0.0, h * 0.5),
        Vec3::new(side_t, d, h),
    );
    bag.primary.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - 0.01, h * 0.5),
        Vec3::new(w, 0.02, h),
    );
    for sz in [0.012, h * 0.5, h - 0.012] {
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, sz),
            Vec3::new(w - 2.0 * side_t, d - 0.02, 0.022),
        );
    }
    // Framed glass doors on front (-Y)
    let frame = 0.042f32;
    let door_cols = if w > 0.55 { 2 } else { 1 };
    let dw = (w - 0.01) / (door_cols as f32);
    for c in 0..door_cols {
        let cx = -w * 0.5 + 0.005 + (c as f32 + 0.5) * dw;
        let fy = -d * 0.5 - 0.008;
        for sx in [-dw * 0.5 + frame * 0.5, dw * 0.5 - frame * 0.5] {
            bag.primary.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx + sx, fy, h * 0.5),
                Vec3::new(frame, 0.018, h - 0.02),
            );
        }
        for sz in [frame * 0.5 + 0.01, h - frame * 0.5 - 0.01] {
            bag.primary.push_oriented_box(
                origin,
                rot,
                Vec3::new(cx, fy, sz),
                Vec3::new((dw - 2.0 * frame).max(0.02), 0.018, frame),
            );
        }
        bag.clear_glass.push_oriented_box(
            origin,
            rot,
            Vec3::new(cx, fy + 0.002, h * 0.5),
            Vec3::new(
                (dw - 2.0 * frame).max(0.02),
                0.006,
                (h - 2.0 * frame - 0.02).max(0.05),
            ),
        );
        let px = if c % 2 == 0 { dw * 0.36 } else { -dw * 0.36 };
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(cx + px, fy - 0.016, h * 0.18),
            Vec3::new(0.014, 0.016, 0.09),
        );
    }
}

fn build_island_waterfall(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = fixture_material(&fx.symbol_type, fx.fill_color);
    bag.accent_mat = countertop_material(&fx.countertop_material, fx.countertop_color);
    bag.metal_mat = hardware_material();
    let stone_t = fx.countertop_thickness_m.max(0.038) as f32;
    let body_w = (w - 2.0 * stone_t).max(0.3);
    let body_d = (d - 0.28).max(0.45);
    let body_h = (h - stone_t).max(0.4);
    // Recessed cabinet box toward +Y leaving seating overhang on -Y
    let box_cy = (d - body_d) * 0.5 - 0.01;
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, box_cy, body_h * 0.5),
        Vec3::new(body_w, body_d, body_h),
        0.006,
    );
    // Top stone slab + left/right waterfall legs down to z=0
    bag.accent.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - stone_t * 0.5),
        Vec3::new(w, d, stone_t),
        0.006,
    );
    for sx in [-w * 0.5 + stone_t * 0.5, w * 0.5 - stone_t * 0.5] {
        bag.accent.push_beveled_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, (h - stone_t) * 0.5),
            Vec3::new(stone_t, d, h - stone_t),
            0.006,
        );
    }
    let cols = ((body_w / 0.55).round() as usize).clamp(2, 4);
    let dw = (body_w - 0.04) / (cols as f32);
    for c in 0..cols {
        let cx = -body_w * 0.5 + 0.02 + (c as f32 + 0.5) * dw;
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(cx, box_cy + body_d * 0.5 + 0.014, body_h * 0.65),
            Vec3::new((dw * 0.4).min(0.18), 0.015, 0.015),
        );
    }
}

fn build_oval_table(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.accent_mat = trim_material();
    let top_t = 0.042f32;
    let leg_h = (h - top_t).max(0.2);
    // Elliptical table top via polygon extrusion + bevel feel
    let segs = 28usize;
    let mut ring: Vec<Vec2> = Vec::with_capacity(segs);
    for i in 0..segs {
        let a = (i as f32) * std::f32::consts::TAU / (segs as f32);
        ring.push(Vec2::new(0.5 * w * a.cos(), 0.5 * d * a.sin()));
    }
    let (sr, cr) = rot.sin_cos();
    let world_poly: Vec<[f64; 2]> = ring
        .into_iter()
        .map(|p| {
            [
                (origin.x + p.x * cr - p.y * sr) as f64,
                (origin.y + p.x * sr + p.y * cr) as f64,
            ]
        })
        .collect();
    bag.primary
        .push_extruded_polygon(&world_poly, &[], origin.z + leg_h, origin.z + h);
    // Sculptural double pedestal bases
    let ped_off = if w > d * 1.35 { w * 0.24 } else { 0.0 };
    if ped_off > 0.05 {
        for sx in [-ped_off, ped_off] {
            bag.primary.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, 0.0, 0.04),
                [0.08, 0.14],
                leg_h - 0.04,
                16,
            );
            bag.primary.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, 0.0, 0.0),
                [0.24, 0.18],
                0.045,
                16,
            );
        }
    } else {
        bag.primary.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, 0.0, 0.04),
            [0.10, 0.16],
            leg_h - 0.04,
            18,
        );
        bag.primary.push_cylinder(
            origin,
            rot,
            Vec3::new(0.0, 0.0, 0.0),
            [0.28, 0.20],
            0.045,
            18,
        );
    }
}

fn build_desk_l_shaped(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    let wing_d = (d * 0.48).clamp(0.50, 0.72);
    let return_w = (w * 0.40).clamp(0.48, 0.72);
    let top_t = 0.036f32;
    // Main rear desktop (+Y) + right return wing (+X)
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - wing_d * 0.5, h - top_t * 0.5),
        Vec3::new(w, wing_d, top_t),
        0.008,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - return_w * 0.5, -wing_d * 0.5, h - top_t * 0.5),
        Vec3::new(return_w, (d - wing_d).max(0.2), top_t),
        0.008,
    );
    // Support leg frames & pedestal drawer cabinet on return end
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(-w * 0.5 + 0.03, d * 0.5 - wing_d * 0.5, (h - top_t) * 0.5),
        Vec3::new(0.04, wing_d - 0.06, h - top_t),
        0.004,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(w * 0.5 - return_w * 0.5, -d * 0.5 + 0.24, (h - top_t) * 0.5),
        Vec3::new(return_w - 0.04, 0.44, h - top_t),
        0.008,
    );
}

#[allow(clippy::too_many_arguments)]
fn build_console_or_credenza(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    open_console: bool,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.metal_mat = hardware_material();
    if open_console {
        let top_t = 0.038f32;
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h - top_t * 0.5),
            Vec3::new(w, d, top_t),
            0.008,
        );
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h * 0.24),
            Vec3::new(w - 0.06, d - 0.04, 0.025),
            0.005,
        );
        for sx in [-w * 0.5 + 0.035, w * 0.5 - 0.035] {
            for sy in [-d * 0.5 + 0.035, d * 0.5 - 0.035] {
                bag.metal.push_cylinder(
                    origin,
                    rot,
                    Vec3::new(sx, sy, 0.0),
                    [0.018, 0.022],
                    h - top_t,
                    10,
                );
            }
        }
    } else {
        build_tv_console(bag, fx, origin, rot, w, d, h);
    }
}

fn build_wall_tv_flat(
    bag: &mut PartBag,
    _fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.metal_mat = MaterialDef {
        name: "MatteBlack".to_string(),
        base_color: [0.12, 0.13, 0.15, 1.0],
        roughness: 0.42,
        metallic: 0.25,
        style: MaterialStyle::BrushedMetal,
        ..MaterialDef::default()
    };
    let mount_d = (d * 0.40).clamp(0.02, 0.05);
    let panel_d = (d * 0.55).clamp(0.025, 0.06);
    // Wall bracket toward +Y
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.5 - mount_d * 0.5, h * 0.5),
        Vec3::new(w * 0.42, mount_d, h * 0.42),
    );
    // Slim bezel frame
    bag.metal.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 + panel_d * 0.5, h * 0.5),
        Vec3::new(w, panel_d, h),
        0.006,
    );
    // Dark glass screen face
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.5 - 0.003, h * 0.5 + 0.01),
        Vec3::new((w - 0.035).max(0.1), 0.008, (h - 0.05).max(0.1)),
    );
}

fn build_fireplace_mantel(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = trim_material();
    if fx.fill_color.is_some() {
        bag.primary_mat = wood_furniture_material(fx.fill_color);
    }
    bag.accent_mat = countertop_material("marble", fx.countertop_color);
    // Hearth slab
    let hearth_h = 0.08f32;
    bag.accent.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -0.06, hearth_h * 0.5),
        Vec3::new(w + 0.14, d + 0.14, hearth_h),
        0.010,
    );
    // Surround jambs + header + top mantel shelf
    let open_w = w * 0.58;
    let open_h = (h * 0.62).max(0.45);
    let side_w = (w - open_w) * 0.5;
    for sx in [-w * 0.5 + side_w * 0.5, w * 0.5 - side_w * 0.5] {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(sx, 0.0, hearth_h + (h - hearth_h) * 0.5),
            Vec3::new(side_w, d * 0.90, h - hearth_h - 0.06),
            0.010,
        );
    }
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(
            0.0,
            0.0,
            hearth_h + open_h + (h - hearth_h - open_h - 0.07) * 0.5,
        ),
        Vec3::new(w, d * 0.92, (h - hearth_h - open_h - 0.07).max(0.12)),
        0.010,
    );
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -0.03, h - 0.035),
        Vec3::new(w + 0.10, d + 0.08, 0.07),
        0.012,
    );
    // Firebox cavity + warm embers glow
    bag.dark_glass.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, d * 0.12, hearth_h + open_h * 0.5),
        Vec3::new(open_w, d * 0.60, open_h),
    );
    bag.luminous.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, -0.02, hearth_h + 0.09),
        Vec3::new(open_w * 0.68, d * 0.30, 0.14),
        0.03,
    );
}

#[allow(clippy::too_many_arguments)]
fn build_area_rug(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    round: bool,
) {
    bag.primary_mat = upholstery_material(fx.fill_color.or(Some([0.74, 0.70, 0.64])));
    bag.accent_mat = upholstery_material(Some([0.58, 0.54, 0.49]));
    let pile_h = h.clamp(0.008, 0.024);
    if round {
        let segs = 32usize;
        let mut ring: Vec<Vec2> = Vec::with_capacity(segs);
        for i in 0..segs {
            let a = (i as f32) * std::f32::consts::TAU / (segs as f32);
            ring.push(Vec2::new(0.5 * w * a.cos(), 0.5 * d * a.sin()));
        }
        let (sr, cr) = rot.sin_cos();
        let world_poly: Vec<[f64; 2]> = ring
            .into_iter()
            .map(|p| {
                [
                    (origin.x + p.x * cr - p.y * sr) as f64,
                    (origin.y + p.x * sr + p.y * cr) as f64,
                ]
            })
            .collect();
        bag.primary
            .push_extruded_polygon(&world_poly, &[], origin.z, origin.z + pile_h);
    } else {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, pile_h * 0.5),
            Vec3::new(w, d, pile_h),
            0.004,
        );
        // Subtle woven border band slightly recessed
        bag.accent.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, pile_h * 0.5 + 0.001),
            Vec3::new((w - 0.16).max(0.2), (d - 0.16).max(0.2), pile_h),
        );
    }
}

fn build_closet_rod_shelf(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = trim_material();
    if fx.fill_color.is_some() {
        bag.primary_mat = wood_furniture_material(fx.fill_color);
    }
    bag.metal_mat = chrome_material();
    // Top shelf slab mounted against +Y back wall
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - 0.016),
        Vec3::new(w, d, 0.032),
        0.004,
    );
    // Chrome hanging rod under shelf
    bag.metal.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, -d * 0.10, h - 0.11),
        Vec3::new(w - 0.04, 0.026, 0.026),
    );
    // Brackets
    let b_count = ((w / 0.85).ceil() as usize).clamp(2, 5);
    for i in 0..b_count {
        let bx = -w * 0.44 + (i as f32) * (w * 0.88 / ((b_count - 1).max(1) as f32));
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(bx, d * 0.15, h - 0.09),
            Vec3::new(0.022, d * 0.65, 0.14),
        );
    }
}

#[allow(clippy::too_many_arguments)]
fn build_rack_or_bench(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
    is_bench: bool,
) {
    bag.metal_mat = hardware_material();
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    for sx in [-w * 0.5 + 0.025, w * 0.5 - 0.025] {
        for sy in [-d * 0.5 + 0.025, d * 0.5 - 0.025] {
            bag.metal.push_oriented_box(
                origin,
                rot,
                Vec3::new(sx, sy, h * 0.5),
                Vec3::new(0.04, 0.04, h),
            );
        }
    }
    if is_bench {
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h - 0.025),
            Vec3::new(w, d, 0.05),
            0.006,
        );
        bag.primary.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, 0.0, h * 0.30),
            Vec3::new(w - 0.06, d - 0.06, 0.026),
        );
    } else {
        for s in 0..5 {
            let sz = 0.12 + (s as f32) * ((h - 0.18) / 4.0);
            bag.primary.push_oriented_box(
                origin,
                rot,
                Vec3::new(0.0, 0.0, sz),
                Vec3::new(w - 0.02, d - 0.02, 0.024),
            );
        }
    }
}

fn build_pool_table(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = wood_furniture_material(fx.fill_color);
    bag.accent_mat = upholstery_material(Some([0.14, 0.44, 0.28]));
    bag.metal_mat = hardware_material();
    let cabinet_h = 0.24f32;
    let rail_z = h - 0.04;
    // Four tapered legs
    for sx in [-w * 0.42, w * 0.42] {
        for sy in [-d * 0.38, d * 0.38] {
            bag.primary.push_beveled_box(
                origin,
                rot,
                Vec3::new(sx, sy, (rail_z - cabinet_h) * 0.5),
                Vec3::new(0.14, 0.14, (rail_z - cabinet_h).max(0.2)),
                0.015,
            );
        }
    }
    // Hardwood apron frame + corner rails
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, rail_z - cabinet_h * 0.5),
        Vec3::new(w, d, cabinet_h),
        0.018,
    );
    // Green baize felt playing bed
    bag.accent.push_oriented_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h - 0.025),
        Vec3::new(w - 0.22, d - 0.22, 0.03),
    );
    // Brass corner pocket plates
    for sx in [-w * 0.47, 0.0, w * 0.47] {
        for sy in [-d * 0.45, d * 0.45] {
            bag.metal.push_cylinder(
                origin,
                rot,
                Vec3::new(sx, sy, h - 0.01),
                [0.055, 0.055],
                0.022,
                12,
            );
        }
    }
}

fn build_filing_cabinet(
    bag: &mut PartBag,
    fx: &FixtureIR,
    origin: Vec3,
    rot: f32,
    w: f32,
    d: f32,
    h: f32,
) {
    bag.primary_mat = electrical_panel_material(fx.fill_color);
    bag.metal_mat = chrome_material();
    bag.primary.push_beveled_box(
        origin,
        rot,
        Vec3::new(0.0, 0.0, h * 0.5),
        Vec3::new(w, d, h),
        0.008,
    );
    let drawers = if h > 0.95 { 4 } else { 2 };
    let dh = (h - 0.08) / (drawers as f32);
    for r in 0..drawers {
        let dz = 0.04 + (r as f32 + 0.5) * dh;
        bag.primary.push_beveled_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 - 0.008, dz),
            Vec3::new(w - 0.03, 0.016, dh - 0.014),
            0.003,
        );
        bag.metal.push_oriented_box(
            origin,
            rot,
            Vec3::new(0.0, -d * 0.5 - 0.020, dz + dh * 0.14),
            Vec3::new(w * 0.34, 0.014, 0.014),
        );
    }
}
