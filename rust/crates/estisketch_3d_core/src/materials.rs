//! Warm architectural PBR & procedural material preset catalog.

use crate::mesh::{MaterialDef, MaterialStyle};
use crate::scene_ir::RgbColor;

fn color3(rgb: Option<[f64; 3]>, fallback: [f32; 3]) -> [f32; 4] {
    if let Some([r, g, b]) = rgb {
        [
            (r as f32).clamp(0.0, 1.0),
            (g as f32).clamp(0.0, 1.0),
            (b as f32).clamp(0.0, 1.0),
            1.0,
        ]
    } else {
        [fallback[0], fallback[1], fallback[2], 1.0]
    }
}

fn with_builtin_pbr(mut mat: MaterialDef, id: &str, tile_scale_m: f32, tint: bool) -> MaterialDef {
    mat.albedo_texture = Some(format!("builtin/{id}/albedo"));
    mat.normal_texture = Some(format!("builtin/{id}/normal"));
    mat.roughness_texture = Some(format!("builtin/{id}/roughness"));
    mat.albedo_texture_is_tinted = tint;
    mat.pattern_scale = tile_scale_m;
    mat
}

/// Return `true` when a wall finish represents uncovered/bare-stud framing.
pub fn is_bare_studs_finish(finish: &str) -> bool {
    matches!(
        finish.trim().to_ascii_lowercase().as_str(),
        "none" | "bare studs" | "exposed studs" | "unfinished"
    )
}

/// Warm SPF dimensional framing lumber material for bare-stud walls.
pub fn framing_lumber_material() -> MaterialDef {
    MaterialDef {
        name: "FramingLumber".to_string(),
        base_color: [0.78, 0.65, 0.45, 1.0],
        roughness: 0.74,
        metallic: 0.0,
        style: MaterialStyle::WoodFine,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Raw interior plywood/OSB backing visible behind studs on one-sided bare-stud walls.
pub fn exposed_wall_backing_material() -> MaterialDef {
    MaterialDef {
        name: "ExposedWallBacking".to_string(),
        base_color: [0.64, 0.52, 0.36, 1.0],
        roughness: 0.86,
        metallic: 0.0,
        style: MaterialStyle::WoodFine,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Resolve an EstiSketch wall finish name & optional RGB tint into a [`MaterialDef`].
pub fn wall_finish_material(finish: &str, rgb_override: Option<[f64; 3]>) -> MaterialDef {
    if is_bare_studs_finish(finish) {
        return exposed_wall_backing_material();
    }
    let lower = finish.trim().to_lowercase();
    if lower.contains("brick") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.58, 0.29, 0.23]),
                roughness: 0.85,
                metallic: 0.0,
                style: MaterialStyle::Brick,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "brick",
            1.2,
            rgb_override.is_some(),
        )
    } else if lower.contains("stone") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.56, 0.54, 0.50]),
                roughness: 0.88,
                metallic: 0.0,
                style: MaterialStyle::Stone,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "stone",
            1.5,
            rgb_override.is_some(),
        )
    } else if lower.contains("metal") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.58, 0.62, 0.66]),
                roughness: 0.38,
                metallic: 0.55,
                style: MaterialStyle::Solid,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "metal_siding",
            0.92,
            true,
        )
    } else if lower.contains("t-111") || lower.contains("t111") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.66, 0.52, 0.36]),
                roughness: 0.82,
                metallic: 0.0,
                style: MaterialStyle::Solid,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "t111_siding",
            1.22,
            true,
        )
    } else if lower.contains("siding") || lower.contains("lap") || lower.contains("board") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.64, 0.68, 0.65]),
                roughness: 0.78,
                metallic: 0.0,
                style: MaterialStyle::Siding,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "siding",
            1.2,
            true,
        )
    } else if lower.contains("tile") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.85, 0.84, 0.80]),
                roughness: 0.42,
                metallic: 0.0,
                style: MaterialStyle::Tile,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "tile_ceramic",
            1.2,
            true,
        )
    } else if lower.contains("concrete") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.64, 0.64, 0.62]),
                roughness: 0.88,
                metallic: 0.0,
                style: MaterialStyle::Concrete,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "concrete",
            2.0,
            rgb_override.is_some(),
        )
    } else if lower.contains("wood") || lower.contains("cedar") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.58, 0.41, 0.27]),
                roughness: 0.68,
                metallic: 0.0,
                style: MaterialStyle::Wood,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "wood_plank",
            1.5,
            rgb_override.is_some(),
        )
    } else if lower.contains("stucco") {
        with_builtin_pbr(
            MaterialDef {
                name: finish.to_string(),
                base_color: color3(rgb_override, [0.87, 0.83, 0.76]),
                roughness: 0.88,
                metallic: 0.0,
                style: MaterialStyle::Solid,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "stucco",
            1.5,
            true,
        )
    } else {
        MaterialDef {
            name: if finish.is_empty() {
                "Drywall".to_string()
            } else {
                finish.to_string()
            },
            base_color: color3(rgb_override, [0.91, 0.89, 0.85]),
            roughness: 0.82,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        }
    }
}

/// Resolve a room floor material from `floor_pattern`, `rotation_deg`, and `scale`.
pub fn floor_material(pattern: &str, rotation_deg: f64, scale: f64) -> MaterialDef {
    let lower = pattern.trim().to_lowercase();
    let base_scale = (scale as f32).clamp(0.25, 4.0);
    let (base, style, rough, pat_scale) = match lower.as_str() {
        "" | "none" => (
            [0.82, 0.80, 0.76, 1.0],
            MaterialStyle::Solid,
            0.78,
            base_scale,
        ),
        "wood_plank" => (
            [0.63, 0.46, 0.30, 1.0],
            MaterialStyle::Wood,
            0.56,
            base_scale,
        ),
        "vinyl_plank" => (
            [0.67, 0.62, 0.56, 1.0],
            MaterialStyle::VinylPlank,
            0.48,
            base_scale,
        ),
        "herringbone" => (
            [0.64, 0.47, 0.30, 1.0],
            MaterialStyle::Herringbone,
            0.54,
            base_scale,
        ),
        "chevron" => (
            [0.62, 0.45, 0.29, 1.0],
            MaterialStyle::Chevron,
            0.54,
            base_scale,
        ),
        "tile_12" => (
            [0.84, 0.82, 0.78, 1.0],
            MaterialStyle::Tile,
            0.42,
            base_scale * (0.3048 / 0.35),
        ),
        "tile_18" => (
            [0.83, 0.81, 0.77, 1.0],
            MaterialStyle::Tile,
            0.42,
            base_scale * (0.4572 / 0.35),
        ),
        "tile_24" => (
            [0.82, 0.80, 0.76, 1.0],
            MaterialStyle::Tile,
            0.42,
            base_scale * (0.6096 / 0.35),
        ),
        "tile_offset_half" => (
            [0.83, 0.81, 0.78, 1.0],
            MaterialStyle::TileOffsetHalf,
            0.42,
            base_scale,
        ),
        "tile_offset_third" => (
            [0.83, 0.81, 0.78, 1.0],
            MaterialStyle::TileOffsetThird,
            0.42,
            base_scale,
        ),
        "tile_hex" => (
            [0.85, 0.84, 0.81, 1.0],
            MaterialStyle::TileHex,
            0.40,
            base_scale,
        ),
        "tile_basketweave" => (
            [0.84, 0.83, 0.79, 1.0],
            MaterialStyle::TileBasketweave,
            0.42,
            base_scale,
        ),
        "carpet_stipple" => (
            [0.76, 0.73, 0.68, 1.0],
            MaterialStyle::CarpetPlush,
            0.95,
            base_scale,
        ),
        "carpet_weave" => (
            [0.73, 0.70, 0.64, 1.0],
            MaterialStyle::CarpetWeave,
            0.92,
            base_scale,
        ),
        "concrete_stipple" => (
            [0.66, 0.66, 0.64, 1.0],
            MaterialStyle::Concrete,
            0.88,
            base_scale,
        ),
        _ if lower.contains("herringbone") => (
            [0.64, 0.47, 0.30, 1.0],
            MaterialStyle::Herringbone,
            0.54,
            base_scale,
        ),
        _ if lower.contains("chevron") => (
            [0.62, 0.45, 0.29, 1.0],
            MaterialStyle::Chevron,
            0.54,
            base_scale,
        ),
        _ if lower.contains("vinyl") || lower.contains("lvp") => (
            [0.67, 0.62, 0.56, 1.0],
            MaterialStyle::VinylPlank,
            0.48,
            base_scale,
        ),
        _ if lower.contains("wood") || lower.contains("plank") => (
            [0.63, 0.46, 0.30, 1.0],
            MaterialStyle::Wood,
            0.56,
            base_scale,
        ),
        _ if lower.contains("hex") => (
            [0.85, 0.84, 0.81, 1.0],
            MaterialStyle::TileHex,
            0.40,
            base_scale,
        ),
        _ if lower.contains("basket") => (
            [0.84, 0.83, 0.79, 1.0],
            MaterialStyle::TileBasketweave,
            0.42,
            base_scale,
        ),
        _ if lower.contains("tile") => (
            [0.82, 0.80, 0.76, 1.0],
            MaterialStyle::Tile,
            0.42,
            base_scale,
        ),
        _ if lower.contains("weave") => (
            [0.73, 0.70, 0.64, 1.0],
            MaterialStyle::CarpetWeave,
            0.92,
            base_scale,
        ),
        _ if lower.contains("carpet") => (
            [0.76, 0.73, 0.68, 1.0],
            MaterialStyle::CarpetPlush,
            0.95,
            base_scale,
        ),
        _ if lower.contains("concrete") => (
            [0.66, 0.66, 0.64, 1.0],
            MaterialStyle::Concrete,
            0.88,
            base_scale,
        ),
        _ => (
            [0.82, 0.80, 0.76, 1.0],
            MaterialStyle::Solid,
            0.78,
            base_scale,
        ),
    };
    let mut mat = MaterialDef {
        name: format!("Floor:{pattern}"),
        base_color: base,
        roughness: rough,
        metallic: 0.0,
        style,
        pattern_scale: pat_scale,
        pattern_rotation_deg: rotation_deg as f32,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    };
    let pbr_spec: Option<(&str, f32, bool)> = match lower.as_str() {
        "wood_plank" => Some(("wood_plank", 1.5 * base_scale, false)),
        "vinyl_plank" => Some(("vinyl_plank", 1.5 * base_scale, false)),
        "tile_12" => Some(("tile_ceramic", 1.2192 * base_scale, true)),
        "tile_18" => Some(("tile_ceramic", 1.8288 * base_scale, true)),
        "tile_24" => Some(("tile_ceramic", 2.4384 * base_scale, true)),
        "tile_hex" => Some(("tile_hex", 1.0 * base_scale, true)),
        "carpet_stipple" => Some(("carpet_plush", 0.8 * base_scale, true)),
        "concrete_stipple" => Some(("concrete", 2.0 * base_scale, false)),
        _ => match style {
            MaterialStyle::Wood => Some(("wood_plank", 1.5 * base_scale, false)),
            MaterialStyle::VinylPlank => Some(("vinyl_plank", 1.5 * base_scale, false)),
            MaterialStyle::Tile => Some(("tile_ceramic", 1.2 * base_scale, true)),
            MaterialStyle::TileHex => Some(("tile_hex", 1.0 * base_scale, true)),
            MaterialStyle::CarpetPlush => Some(("carpet_plush", 0.8 * base_scale, true)),
            MaterialStyle::Concrete => Some(("concrete", 2.0 * base_scale, false)),
            _ => None,
        },
    };
    if let Some((id, pbr_scale, tint)) = pbr_spec {
        mat = with_builtin_pbr(mat, id, pbr_scale, tint);
    }
    mat
}

/// Ceiling surface material (soft matte architectural white).
pub fn ceiling_material() -> MaterialDef {
    ceiling_material_for_pattern("none", 0.0, 1.0, None)
}

/// Resolve a room ceiling material from `pattern`, `rotation_deg`, `scale`, and optional sRGB `color`.
pub fn ceiling_material_for_pattern(
    pattern: &str,
    rotation_deg: f64,
    scale: f64,
    color: Option<[f64; 3]>,
) -> MaterialDef {
    let lower = pattern.trim().to_lowercase();
    let base_scale = (scale as f32).clamp(0.25, 4.0);
    struct CeilingSpec {
        base: [f32; 4],
        style: MaterialStyle,
        rough: f32,
        metallic: f32,
        pat_scale: f32,
        pbr_spec: Option<(&'static str, f32)>,
    }
    let spec = match lower.as_str() {
        "" | "none" => CeilingSpec {
            base: [0.94, 0.93, 0.91, 1.0],
            style: MaterialStyle::Solid,
            rough: 0.90,
            metallic: 0.0,
            pat_scale: base_scale,
            pbr_spec: None,
        },
        "wood_plank" => CeilingSpec {
            base: [0.68, 0.52, 0.36, 1.0],
            style: MaterialStyle::Wood,
            rough: 0.56,
            metallic: 0.0,
            pat_scale: base_scale,
            pbr_spec: Some(("wood_plank", 1.5 * base_scale)),
        },
        "shiplap" => CeilingSpec {
            base: [0.95, 0.94, 0.92, 1.0],
            style: MaterialStyle::VinylPlank,
            rough: 0.62,
            metallic: 0.0,
            pat_scale: base_scale * 0.95,
            pbr_spec: None,
        },
        "beadboard" => CeilingSpec {
            base: [0.95, 0.94, 0.91, 1.0],
            style: MaterialStyle::Wood,
            rough: 0.58,
            metallic: 0.0,
            pat_scale: base_scale * 0.45,
            pbr_spec: None,
        },
        "coffered" => CeilingSpec {
            base: [0.94, 0.93, 0.90, 1.0],
            style: MaterialStyle::Tile,
            rough: 0.78,
            metallic: 0.0,
            pat_scale: base_scale * (1.2192 / 0.35),
            pbr_spec: None,
        },
        "acoustic_tile" => CeilingSpec {
            base: [0.93, 0.93, 0.91, 1.0],
            style: MaterialStyle::Tile,
            rough: 0.92,
            metallic: 0.0,
            pat_scale: base_scale * (0.6096 / 0.35),
            pbr_spec: None,
        },
        "popcorn" => CeilingSpec {
            base: [0.95, 0.94, 0.92, 1.0],
            style: MaterialStyle::Concrete,
            rough: 0.95,
            metallic: 0.0,
            pat_scale: base_scale * 0.35,
            pbr_spec: None,
        },
        "tin_tile" => CeilingSpec {
            base: [0.84, 0.82, 0.78, 1.0],
            style: MaterialStyle::TileBasketweave,
            rough: 0.34,
            metallic: 0.55,
            pat_scale: base_scale * 0.85,
            pbr_spec: None,
        },
        "concrete_stipple" => CeilingSpec {
            base: [0.74, 0.74, 0.72, 1.0],
            style: MaterialStyle::Concrete,
            rough: 0.86,
            metallic: 0.0,
            pat_scale: base_scale,
            pbr_spec: Some(("concrete", 2.0 * base_scale)),
        },
        _ => CeilingSpec {
            base: [0.94, 0.93, 0.91, 1.0],
            style: MaterialStyle::Solid,
            rough: 0.90,
            metallic: 0.0,
            pat_scale: base_scale,
            pbr_spec: None,
        },
    };

    let base_color = match color {
        Some([r, g, b]) => [
            r.clamp(0.0, 1.0) as f32,
            g.clamp(0.0, 1.0) as f32,
            b.clamp(0.0, 1.0) as f32,
            1.0,
        ],
        None => spec.base,
    };
    let is_default_name = (lower.is_empty() || lower == "none") && color.is_none();
    let name = if is_default_name {
        "Ceiling".to_string()
    } else if lower.is_empty() || lower == "none" {
        "Ceiling:none".to_string()
    } else {
        format!("Ceiling:{lower}")
    };

    let mut mat = MaterialDef {
        name,
        base_color,
        roughness: spec.rough,
        metallic: spec.metallic,
        style: spec.style,
        pattern_scale: spec.pat_scale,
        pattern_rotation_deg: rotation_deg as f32,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    };
    if let Some((id, pbr_scale)) = spec.pbr_spec {
        mat = with_builtin_pbr(mat, id, pbr_scale, color.is_some());
    }
    mat
}

/// Roof covering material from `RoofIR.material`.
pub fn roof_material(material: &str) -> MaterialDef {
    let lower = material.trim().to_lowercase();
    if lower.contains("metal") || lower.contains("standing") {
        with_builtin_pbr(
            MaterialDef {
                name: material.to_string(),
                base_color: [0.33, 0.37, 0.40, 1.0],
                roughness: 0.38,
                metallic: 0.65,
                style: MaterialStyle::Siding,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "roof_metal",
            1.2,
            true,
        )
    } else if lower.contains("tile") || lower.contains("clay") {
        MaterialDef {
            name: material.to_string(),
            base_color: [0.68, 0.36, 0.24, 1.0],
            roughness: 0.68,
            metallic: 0.0,
            style: MaterialStyle::Shingle,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        }
    } else {
        with_builtin_pbr(
            MaterialDef {
                name: material.to_string(),
                base_color: [0.27, 0.28, 0.30, 1.0],
                roughness: 0.88,
                metallic: 0.0,
                style: MaterialStyle::Shingle,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "shingle",
            1.2,
            false,
        )
    }
}

/// Poured concrete foundation footer material.
pub fn concrete_material() -> MaterialDef {
    with_builtin_pbr(
        MaterialDef {
            name: "Concrete".to_string(),
            base_color: [0.58, 0.58, 0.56, 1.0],
            roughness: 0.90,
            metallic: 0.0,
            style: MaterialStyle::Concrete,
            pattern_scale: 1.2,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "concrete",
        2.0,
        false,
    )
}

/// Residential lawn grass PBR material backed by `builtin/grass/*` maps.
pub fn grass_material() -> MaterialDef {
    with_builtin_pbr(
        MaterialDef {
            name: "Grass".to_string(),
            base_color: [0.31, 0.43, 0.22, 1.0],
            roughness: 0.88,
            metallic: 0.0,
            style: MaterialStyle::Grass,
            pattern_scale: 2.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "grass",
        2.0,
        false,
    )
}

/// Trim, casing, and painted baseboard material.
pub fn trim_material() -> MaterialDef {
    trim_material_with_color(None)
}

/// Trim, casing, crown, chair-rail, and baseboard material with optional sRGB tint override.
pub fn trim_material_with_color(rgb_override: Option<RgbColor>) -> MaterialDef {
    MaterialDef {
        name: "Trim".to_string(),
        base_color: color3(rgb_override, [0.95, 0.94, 0.91]),
        roughness: 0.45,
        metallic: 0.0,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Resolve an architectural wall tile or backsplash material from pattern, scale, and tint.
pub fn wall_tile_material(
    pattern: &str,
    scale: f64,
    rgb_override: Option<RgbColor>,
) -> MaterialDef {
    let lower = pattern.trim().to_lowercase();
    let base_scale = (scale as f32).clamp(0.25, 4.0);
    let (style, pat_scale, rot_deg, tex_key, name) = match lower.as_str() {
        "subway" => (
            MaterialStyle::TileOffsetHalf,
            base_scale * 0.65,
            0.0,
            "tile_ceramic",
            "WallTileSubway",
        ),
        "subway_vertical" => (
            MaterialStyle::Tile,
            base_scale * 0.65,
            90.0,
            "tile_ceramic",
            "WallTileSubwayVertical",
        ),
        "grid_square" => (
            MaterialStyle::Tile,
            base_scale * 0.72,
            0.0,
            "tile_ceramic",
            "WallTileGrid",
        ),
        "herringbone" => (
            MaterialStyle::Herringbone,
            base_scale * 0.75,
            0.0,
            "tile_ceramic",
            "WallTileHerringbone",
        ),
        "chevron" => (
            MaterialStyle::Chevron,
            base_scale * 0.75,
            0.0,
            "tile_ceramic",
            "WallTileChevron",
        ),
        "hex" => (
            MaterialStyle::TileHex,
            base_scale * 0.60,
            0.0,
            "tile_hex",
            "WallTileHex",
        ),
        "diagonal" => (
            MaterialStyle::Tile,
            base_scale * 0.75,
            45.0,
            "tile_ceramic",
            "WallTileDiagonal",
        ),
        "large_format" => (
            MaterialStyle::TileOffsetHalf,
            base_scale * 1.45,
            0.0,
            "tile_ceramic",
            "WallTileLargeFormat",
        ),
        _ => (
            MaterialStyle::Tile,
            base_scale,
            0.0,
            "tile_ceramic",
            "WallTile",
        ),
    };
    with_builtin_pbr(
        MaterialDef {
            name: name.to_string(),
            base_color: color3(rgb_override, [0.92, 0.91, 0.89]),
            roughness: 0.34,
            metallic: 0.0,
            style,
            pattern_scale: pat_scale,
            pattern_rotation_deg: rot_deg,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        tex_key,
        pat_scale,
        true,
    )
}

/// Door panel wood/painted finish.
pub fn door_leaf_material(style: &str) -> MaterialDef {
    let lower = style.to_lowercase();
    if lower.contains("garage") {
        MaterialDef {
            name: "GarageDoor".to_string(),
            base_color: [0.89, 0.88, 0.85, 1.0],
            roughness: 0.50,
            metallic: 0.15,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        }
    } else {
        MaterialDef {
            name: "DoorLeaf".to_string(),
            base_color: [0.86, 0.82, 0.76, 1.0],
            roughness: 0.55,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        }
    }
}

/// Site-built barn swing door leaf material (`T-111` vertical wood grooves or `Plywood`).
pub fn barn_door_leaf_material(panel_material: &str) -> MaterialDef {
    let lower = panel_material.trim().to_lowercase();
    if lower.contains("ply") {
        with_builtin_pbr(
            MaterialDef {
                name: "BarnDoorPlywood".to_string(),
                base_color: [0.74, 0.60, 0.42, 1.0],
                roughness: 0.76,
                metallic: 0.0,
                style: MaterialStyle::Wood,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "wood_plank",
            1.8,
            true,
        )
    } else {
        with_builtin_pbr(
            MaterialDef {
                name: "BarnDoorT111".to_string(),
                base_color: [0.64, 0.49, 0.33, 1.0],
                roughness: 0.82,
                metallic: 0.0,
                style: MaterialStyle::Solid,
                pattern_scale: 1.0,
                pattern_rotation_deg: 0.0,
                transparent: false,
                albedo_texture: None,
                ..MaterialDef::default()
            },
            "t111_siding",
            1.22,
            true,
        )
    }
}

/// Architectural translucent glass pane material.
pub fn glass_material() -> MaterialDef {
    MaterialDef {
        name: "Glass".to_string(),
        base_color: [0.58, 0.78, 0.88, 0.36],
        roughness: 0.08,
        metallic: 0.10,
        style: MaterialStyle::Glass,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: true,
        albedo_texture: None,
        transmission: 0.88,
        ..MaterialDef::default()
    }
}

/// Warm oak tread material for stairs.
pub fn stair_tread_material() -> MaterialDef {
    MaterialDef {
        name: "StairTread".to_string(),
        base_color: [0.58, 0.40, 0.24, 1.0],
        roughness: 0.52,
        metallic: 0.0,
        style: MaterialStyle::Wood,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Dark architectural bronze/iron railing metal.
pub fn railing_material() -> MaterialDef {
    MaterialDef {
        name: "RailingMetal".to_string(),
        base_color: [0.20, 0.21, 0.23, 1.0],
        roughness: 0.35,
        metallic: 0.75,
        style: MaterialStyle::BrushedMetal,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Cabinet/fixture body material with optional custom RGB tint.
pub fn fixture_material(symbol_type: &str, rgb_override: Option<[f64; 3]>) -> MaterialDef {
    let lower = symbol_type.to_lowercase();
    let default_col = if lower.contains("fridge")
        || lower.contains("range")
        || lower.contains("oven")
        || lower.contains("dishwasher")
        || lower.contains("microwave")
    {
        [0.72, 0.74, 0.76]
    } else if lower.contains("toilet")
        || lower.contains("tub")
        || lower.contains("sink")
        || lower.contains("shower")
    {
        [0.95, 0.96, 0.97]
    } else {
        [0.82, 0.80, 0.76]
    };
    let metallic = if lower.contains("fridge") || lower.contains("range") {
        0.55
    } else {
        0.0
    };
    MaterialDef {
        name: format!("Fixture:{symbol_type}"),
        base_color: color3(rgb_override, default_col),
        roughness: if metallic > 0.1 { 0.35 } else { 0.55 },
        metallic,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Countertop slab material.
pub fn countertop_material(name: &str, rgb_override: Option<[f64; 3]>) -> MaterialDef {
    let lower = name.to_lowercase();
    let (default_col, style, roughness) = if lower.contains("marble") {
        ([0.95, 0.94, 0.92], MaterialStyle::Marble, 0.22)
    } else if lower.contains("granite") {
        ([0.44, 0.43, 0.42], MaterialStyle::Granite, 0.25)
    } else if lower.contains("quartz") {
        ([0.93, 0.92, 0.90], MaterialStyle::Granite, 0.26)
    } else if lower.contains("butcher") || lower.contains("wood") {
        ([0.64, 0.46, 0.28], MaterialStyle::WoodFine, 0.48)
    } else if lower.contains("concrete") {
        ([0.66, 0.66, 0.64], MaterialStyle::Concrete, 0.65)
    } else {
        ([0.92, 0.91, 0.89], MaterialStyle::Solid, 0.30)
    };
    MaterialDef {
        name: format!("Countertop:{name}"),
        base_color: color3(rgb_override, default_col),
        roughness,
        metallic: 0.0,
        style,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Brushed nickel/bronze cabinet pulls, levers, and hardware handles.
pub fn hardware_material() -> MaterialDef {
    MaterialDef {
        name: "HardwareNickel".to_string(),
        base_color: [0.68, 0.69, 0.71, 1.0],
        roughness: 0.28,
        metallic: 0.85,
        style: MaterialStyle::BrushedMetal,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Bright chrome faucet, drain, and shower trim material.
pub fn chrome_material() -> MaterialDef {
    MaterialDef {
        name: "Chrome".to_string(),
        base_color: [0.85, 0.87, 0.90, 1.0],
        roughness: 0.14,
        metallic: 0.95,
        style: MaterialStyle::BrushedMetal,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Glossy vitreous porcelain for toilets, bathtubs, and vanity sinks.
pub fn porcelain_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "Porcelain".to_string(),
        base_color: color3(rgb_override, [0.96, 0.96, 0.95]),
        roughness: 0.18,
        metallic: 0.0,
        style: MaterialStyle::Porcelain,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Brushed stainless steel for sinks, ranges, fridges, and range hoods.
pub fn stainless_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "StainlessSteel".to_string(),
        base_color: color3(rgb_override, [0.74, 0.76, 0.78]),
        roughness: 0.28,
        metallic: 0.85,
        style: MaterialStyle::BrushedMetal,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Dark tinted glass/ceramic surface for oven doors, cooktops, TVs, and microwaves.
pub fn appliance_glass_material() -> MaterialDef {
    MaterialDef {
        name: "ApplianceDarkGlass".to_string(),
        base_color: [0.10, 0.11, 0.13, 1.0],
        roughness: 0.12,
        metallic: 0.20,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Soft woven upholstery fabric for sofas, armchairs, and dining cushions.
pub fn upholstery_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "Upholstery".to_string(),
        base_color: color3(rgb_override, [0.55, 0.60, 0.64]),
        roughness: 0.88,
        metallic: 0.0,
        style: MaterialStyle::FabricWoven,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Warm crisp linen material for mattresses, duvets, and pillows.
pub fn fabric_linen_material() -> MaterialDef {
    MaterialDef {
        name: "BedLinen".to_string(),
        base_color: [0.93, 0.91, 0.88, 1.0],
        roughness: 0.90,
        metallic: 0.0,
        style: MaterialStyle::FabricWoven,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Warm luminous acrylic/frosted-glass diffuser material for light fixtures.
pub fn light_diffuser_material() -> MaterialDef {
    MaterialDef {
        name: "LightDiffuser".to_string(),
        base_color: [1.0, 0.97, 0.88, 1.0],
        roughness: 0.22,
        metallic: 0.0,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        emission: [48.0, 42.0, 33.0],
        ..MaterialDef::default()
    }
}

/// Satin-white ceiling housing and louver grille material for exhaust fans.
pub fn vent_grille_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "VentGrille".to_string(),
        base_color: color3(rgb_override, [0.95, 0.95, 0.94]),
        roughness: 0.45,
        metallic: 0.0,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Natural warm furniture wood for tables, desks, nightstands, dressers, and shelves.
pub fn wood_furniture_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "WoodFurniture".to_string(),
        base_color: color3(rgb_override, [0.56, 0.39, 0.25]),
        roughness: 0.50,
        metallic: 0.0,
        style: MaterialStyle::WoodFine,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Painted steel enclosure finish for main breaker panels and subpanels.
pub fn electrical_panel_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "ElectricalPanelSteel".to_string(),
        base_color: color3(rgb_override, [0.50, 0.54, 0.58]),
        roughness: 0.44,
        metallic: 0.35,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Satin brass finish for flush floor outlets and decorative architectural hardware.
pub fn brass_hardware_material(rgb_override: Option<[f64; 3]>) -> MaterialDef {
    MaterialDef {
        name: "BrassHardware".to_string(),
        base_color: color3(rgb_override, [0.68, 0.56, 0.34]),
        roughness: 0.32,
        metallic: 0.78,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Architectural / structural column material preset with optional RGB override.
pub fn column_material(material: &str, rgb_override: Option<[f64; 3]>) -> MaterialDef {
    let lower = material.trim().to_lowercase();
    match lower.as_str() {
        "steel" | "metal" | "iron" => MaterialDef {
            name: "ColumnSteel".to_string(),
            base_color: color3(rgb_override, [0.46, 0.51, 0.57]),
            roughness: 0.32,
            metallic: 0.85,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "concrete" => MaterialDef {
            name: "ColumnConcrete".to_string(),
            base_color: color3(rgb_override, [0.66, 0.66, 0.64]),
            roughness: 0.88,
            metallic: 0.0,
            style: MaterialStyle::Concrete,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "brick" => MaterialDef {
            name: "ColumnBrick".to_string(),
            base_color: color3(rgb_override, [0.58, 0.29, 0.23]),
            roughness: 0.85,
            metallic: 0.0,
            style: MaterialStyle::Brick,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "stone" => MaterialDef {
            name: "ColumnStone".to_string(),
            base_color: color3(rgb_override, [0.58, 0.55, 0.51]),
            roughness: 0.86,
            metallic: 0.0,
            style: MaterialStyle::Stone,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "painted_wood" | "painted" | "white" => MaterialDef {
            name: "ColumnPaintedWood".to_string(),
            base_color: color3(rgb_override, [0.93, 0.92, 0.89]),
            roughness: 0.50,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "cedar" => MaterialDef {
            name: "ColumnCedar".to_string(),
            base_color: color3(rgb_override, [0.64, 0.38, 0.22]),
            roughness: 0.68,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        _ => MaterialDef {
            name: "ColumnWood".to_string(),
            base_color: color3(rgb_override, [0.62, 0.45, 0.29]),
            roughness: 0.65,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
    }
}

/// Architectural / structural beam material preset with optional RGB override.
pub fn beam_material(material: &str, rgb_override: Option<[f64; 3]>) -> MaterialDef {
    let lower = material.trim().to_lowercase();
    match lower.as_str() {
        "steel" | "metal" | "iron" => MaterialDef {
            name: "BeamSteel".to_string(),
            base_color: color3(rgb_override, [0.36, 0.42, 0.49]),
            roughness: 0.35,
            metallic: 0.85,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "concrete" => MaterialDef {
            name: "BeamConcrete".to_string(),
            base_color: color3(rgb_override, [0.66, 0.66, 0.64]),
            roughness: 0.85,
            metallic: 0.0,
            style: MaterialStyle::Concrete,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "lvl" => MaterialDef {
            name: "BeamLVL".to_string(),
            base_color: color3(rgb_override, [0.78, 0.60, 0.33]),
            roughness: 0.65,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "glulam" => MaterialDef {
            name: "BeamGlulam".to_string(),
            base_color: color3(rgb_override, [0.68, 0.45, 0.23]),
            roughness: 0.60,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "treated_wood" | "pt_wood" | "pressure_treated" => MaterialDef {
            name: "BeamTreatedWood".to_string(),
            base_color: color3(rgb_override, [0.46, 0.44, 0.31]),
            roughness: 0.82,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "cedar" => MaterialDef {
            name: "BeamCedar".to_string(),
            base_color: color3(rgb_override, [0.64, 0.38, 0.22]),
            roughness: 0.75,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "painted_wood" | "painted" | "white" => MaterialDef {
            name: "BeamPaintedWood".to_string(),
            base_color: color3(rgb_override, [0.92, 0.91, 0.88]),
            roughness: 0.45,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        _ => MaterialDef {
            name: "BeamWood".to_string(),
            base_color: color3(rgb_override, [0.65, 0.48, 0.31]),
            roughness: 0.72,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
    }
}

/// Architectural guardrail/railing material preset with optional RGB override.
pub fn railing_custom_material(material: &str, rgb_override: Option<[f64; 3]>) -> MaterialDef {
    let lower = material.trim().to_lowercase();
    match lower.as_str() {
        "metal" | "iron" | "steel" => MaterialDef {
            name: "RailingMetalCustom".to_string(),
            base_color: color3(rgb_override, [0.20, 0.21, 0.24]),
            roughness: 0.35,
            metallic: 0.80,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "aluminum" => MaterialDef {
            name: "RailingAluminum".to_string(),
            base_color: color3(rgb_override, [0.62, 0.65, 0.70]),
            roughness: 0.30,
            metallic: 0.85,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "vinyl" | "composite" => MaterialDef {
            name: "RailingVinyl".to_string(),
            base_color: color3(rgb_override, [0.93, 0.93, 0.91]),
            roughness: 0.40,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "cedar" => MaterialDef {
            name: "RailingCedar".to_string(),
            base_color: color3(rgb_override, [0.64, 0.38, 0.22]),
            roughness: 0.75,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        "painted_wood" | "painted" | "white" => MaterialDef {
            name: "RailingPaintedWood".to_string(),
            base_color: color3(rgb_override, [0.92, 0.91, 0.88]),
            roughness: 0.45,
            metallic: 0.0,
            style: MaterialStyle::Solid,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
        _ => MaterialDef {
            name: "RailingWood".to_string(),
            base_color: color3(rgb_override, [0.68, 0.50, 0.32]),
            roughness: 0.72,
            metallic: 0.0,
            style: MaterialStyle::Wood,
            pattern_scale: 1.0,
            pattern_rotation_deg: 0.0,
            transparent: false,
            albedo_texture: None,
            ..MaterialDef::default()
        },
    }
}

/// Stainless steel wire cable material for horizontal cable guardrails.
pub fn cable_metal_material() -> MaterialDef {
    MaterialDef {
        name: "RailingCableSteel".to_string(),
        base_color: [0.70, 0.73, 0.76, 1.0],
        roughness: 0.25,
        metallic: 0.90,
        style: MaterialStyle::Solid,
        pattern_scale: 1.0,
        pattern_rotation_deg: 0.0,
        transparent: false,
        albedo_texture: None,
        ..MaterialDef::default()
    }
}

/// Infer the best procedural [`MaterialStyle`] for a canonical slot or imported material name.
pub fn infer_style_from_slot_name(
    name: &str,
    metallic: f32,
    roughness: f32,
    transparent: bool,
) -> MaterialStyle {
    if transparent {
        return MaterialStyle::Glass;
    }
    let lower = name.trim().to_lowercase();
    if lower.contains("glass") || lower.contains("mirror") {
        if lower.contains("appliance") || lower.contains("dark") {
            return MaterialStyle::Solid;
        }
        return MaterialStyle::Glass;
    }
    if lower.contains("wood")
        || lower.contains("oak")
        || lower.contains("walnut")
        || lower.contains("maple")
        || lower.contains("teak")
        || lower.contains("timber")
        || lower.contains("butcher")
    {
        return MaterialStyle::WoodFine;
    }
    if lower.contains("leather") || lower.contains("hide") {
        return MaterialStyle::Leather;
    }
    if lower.contains("upholstery")
        || lower.contains("cushion")
        || lower.contains("fabric")
        || lower.contains("linen")
        || lower.contains("bedding")
        || lower.contains("pillow")
        || lower.contains("cloth")
        || lower.contains("rug")
        || lower.contains("velvet")
    {
        return MaterialStyle::FabricWoven;
    }
    if lower.contains("porcelain") || lower.contains("ceramic") || lower.contains("enamel") {
        return MaterialStyle::Porcelain;
    }
    if lower.contains("marble") {
        return MaterialStyle::Marble;
    }
    if lower.contains("granite") || lower.contains("quartz") || lower.contains("countertop") {
        return MaterialStyle::Granite;
    }
    if lower.contains("foliage") || lower.contains("leaf") || lower.contains("plant") {
        return MaterialStyle::Foliage;
    }
    if lower.contains("terracotta") || lower.contains("stone") {
        return MaterialStyle::Stone;
    }
    if lower.contains("concrete") {
        return MaterialStyle::Concrete;
    }
    if lower.contains("stainless")
        || lower.contains("chrome")
        || lower.contains("brass")
        || lower.contains("nickel")
        || lower.contains("steel")
        || lower.contains("metal")
        || lower.contains("matteblack")
        || metallic >= 0.45
    {
        return MaterialStyle::BrushedMetal;
    }
    if roughness <= 0.25 && metallic < 0.1 {
        return MaterialStyle::Porcelain;
    }
    MaterialStyle::Solid
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_floor_patterns_resolve_to_expected_styles_and_scales() {
        assert_eq!(floor_material("none", 0.0, 1.0).style, MaterialStyle::Solid);
        assert_eq!(floor_material("", 0.0, 1.0).style, MaterialStyle::Solid);
        assert_eq!(
            floor_material("wood_plank", 0.0, 1.0).style,
            MaterialStyle::Wood
        );
        assert_eq!(
            floor_material("vinyl_plank", 0.0, 1.0).style,
            MaterialStyle::VinylPlank
        );
        assert_eq!(
            floor_material("herringbone", 0.0, 1.0).style,
            MaterialStyle::Herringbone
        );
        assert_eq!(
            floor_material("chevron", 0.0, 1.0).style,
            MaterialStyle::Chevron
        );

        let t12 = floor_material("tile_12", 0.0, 1.0);
        let t18 = floor_material("tile_18", 0.0, 1.0);
        let t24 = floor_material("tile_24", 0.0, 1.0);
        assert_eq!(t12.style, MaterialStyle::Tile);
        assert_eq!(t18.style, MaterialStyle::Tile);
        assert_eq!(t24.style, MaterialStyle::Tile);
        assert!(t12.pattern_scale < t18.pattern_scale && t18.pattern_scale < t24.pattern_scale);

        assert_eq!(
            floor_material("tile_offset_half", 0.0, 1.0).style,
            MaterialStyle::TileOffsetHalf
        );
        assert_eq!(
            floor_material("tile_offset_third", 0.0, 1.0).style,
            MaterialStyle::TileOffsetThird
        );
        assert_eq!(
            floor_material("tile_hex", 0.0, 1.0).style,
            MaterialStyle::TileHex
        );
        assert_eq!(
            floor_material("tile_basketweave", 0.0, 1.0).style,
            MaterialStyle::TileBasketweave
        );
        assert_eq!(
            floor_material("carpet_stipple", 0.0, 1.0).style,
            MaterialStyle::CarpetPlush
        );
        assert_eq!(
            floor_material("carpet_weave", 0.0, 1.0).style,
            MaterialStyle::CarpetWeave
        );
        assert_eq!(
            floor_material("concrete_stipple", 0.0, 1.0).style,
            MaterialStyle::Concrete
        );
    }

    #[test]
    fn glass_diffuser_and_opaque_materials_expose_pbr_flags() {
        let glass = glass_material();
        let glass_pbr = glass.pbr_params();
        assert!(glass_pbr.is_glass);
        assert!(glass_pbr.transmission > 0.5);
        assert!(!glass_pbr.is_emissive);

        let diffuser = light_diffuser_material();
        let diff_pbr = diffuser.pbr_params();
        assert!(diff_pbr.is_emissive);
        assert!(diff_pbr.emission.iter().all(|&c| c > 0.0));
        assert!(!diff_pbr.is_glass);

        let drywall = wall_finish_material("Drywall", None);
        let wall_pbr = drywall.pbr_params();
        assert!(!wall_pbr.is_glass);
        assert!(!wall_pbr.is_emissive);
        assert_eq!(wall_pbr.transmission, 0.0);
    }

    #[test]
    fn metal_siding_uses_vertical_metal_pbr_and_supports_tint() {
        let default_mat = wall_finish_material("Metal Siding", None);
        assert_eq!(
            default_mat.albedo_texture.as_deref(),
            Some("builtin/metal_siding/albedo")
        );
        assert!(default_mat.metallic > 0.5);
        assert!(default_mat.albedo_texture_is_tinted);

        let tinted = wall_finish_material("Metal Siding", Some([0.2, 0.35, 0.55]));
        assert_eq!(
            tinted.albedo_texture.as_deref(),
            Some("builtin/metal_siding/albedo")
        );
        assert!(tinted.metallic > 0.5);
        assert!(tinted.albedo_texture_is_tinted);
        assert!((tinted.base_color[0] - 0.2).abs() < 1e-5);
        assert!((tinted.base_color[1] - 0.35).abs() < 1e-5);
        assert!((tinted.base_color[2] - 0.55).abs() < 1e-5);
    }

    #[test]
    fn t111_siding_uses_vertical_grooved_pbr_and_supports_tint() {
        let default_mat = wall_finish_material("T-111 Siding", None);
        assert_eq!(
            default_mat.albedo_texture.as_deref(),
            Some("builtin/t111_siding/albedo")
        );
        assert!(default_mat.albedo_texture_is_tinted);
        assert_eq!(default_mat.pattern_rotation_deg, 0.0);
        assert!((default_mat.pattern_scale - 1.22).abs() < 1e-5);

        let tinted = wall_finish_material("T-111 Siding", Some([0.45, 0.30, 0.20]));
        assert_eq!(
            tinted.albedo_texture.as_deref(),
            Some("builtin/t111_siding/albedo")
        );
        assert!(tinted.albedo_texture_is_tinted);
        assert!((tinted.base_color[0] - 0.45).abs() < 1e-5);
        assert!((tinted.base_color[1] - 0.30).abs() < 1e-5);
        assert!((tinted.base_color[2] - 0.20).abs() < 1e-5);

        let barn_mat = barn_door_leaf_material("T-111");
        assert_eq!(
            barn_mat.albedo_texture.as_deref(),
            Some("builtin/t111_siding/albedo")
        );
        assert!(barn_mat.albedo_texture_is_tinted);
        assert_eq!(barn_mat.pattern_rotation_deg, 0.0);
    }
}
