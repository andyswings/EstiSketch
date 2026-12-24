//! Pure-Rust BVH acceleration and ray-triangle picking for compiled architectural meshes.
//!
//! Coordinates and distances are expressed in **meters** (Z-up right-handed world space).

use glam::Vec3;
use serde::{Deserialize, Serialize};

use crate::bvh::{Ray, SceneBvh};
use crate::mesh::BuiltSceneMesh;

const MIN_HIT_DIST_M: f32 = 1e-4;

/// Closest raycast intersection against a compiled 3D scene mesh.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct PickHit {
    /// Source `SceneIR` entity identifier (e.g., wall ID, opening ID, fixture ID).
    pub entity_id: String,
    /// Entity category (`"wall"`, `"opening"`, `"room"`, `"roof"`, `"stair"`, `"fixture"`, etc.).
    pub entity_kind: String,
    /// Mesh sub-part identifier (`"LeftFace"`, `"RightFace"`, `"RoofDeck"`, `"Floor"`, etc.).
    pub sub_part: String,
    /// Intersection point `[x, y, z]` in **meters** (Z-up world space).
    pub world_pos_m: [f32; 3],
    /// Unit surface normal `[nx, ny, nz]` facing back toward the ray origin.
    pub normal: [f32; 3],
    /// Distance from the ray origin along normalized ray direction in **meters**.
    pub distance_m: f32,
}

/// Shared visibility filter ensuring raycast picking matches OpenGL Dollhouse & Auto-Hide Roofs.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct PickFilter {
    /// When true, roofs and room ceilings are ignored by both rendering and picking.
    pub hide_roofs: bool,
    /// Optional active Dollhouse level identifier.
    pub dollhouse_level_id: Option<String>,
    /// Ceiling Z cutoff (`elevation_m + height_m` in **meters**) for the active Dollhouse level.
    pub level_cutoff_z_m: Option<f32>,
}

/// Return true if a mesh part should be both rendered and pickable under `filter`.
pub fn is_part_visible(
    level_id: &str,
    is_roof_or_ceiling: bool,
    z_min_m: f32,
    z_max_m: f32,
    filter: &PickFilter,
) -> bool {
    if filter.hide_roofs && is_roof_or_ceiling {
        return false;
    }
    if let Some(cutoff) = filter.level_cutoff_z_m {
        if let Some(ref active_id) = filter.dollhouse_level_id {
            if level_id != *active_id && z_min_m > cutoff - 0.05 {
                return false;
            }
        }
        if z_max_m > cutoff + 0.15 && is_roof_or_ceiling {
            return false;
        }
    }
    true
}

/// Spatial BVH raycast accelerator built from a compiled [`BuiltSceneMesh`].
#[derive(Default)]
pub struct ScenePicker {
    bvh: SceneBvh,
}

impl ScenePicker {
    /// Construct an interactive raycast picker for all sub-parts in `mesh`.
    pub fn from_mesh(mesh: &BuiltSceneMesh) -> Self {
        Self {
            bvh: SceneBvh::from_mesh(mesh),
        }
    }

    /// Return number of pickable mesh parts indexed by this picker.
    pub fn part_count(&self) -> usize {
        self.bvh.part_count()
    }

    /// Read-only access to the underlying two-level [`SceneBvh`] acceleration structure.
    pub fn bvh(&self) -> &SceneBvh {
        &self.bvh
    }

    /// Cast a ray in world **meters** (`origin_m`, `dir_m`) and return the closest visible hit.
    pub fn pick_ray(&self, origin_m: Vec3, dir_m: Vec3, filter: &PickFilter) -> Option<PickHit> {
        let ray = Ray::with_bounds(origin_m, dir_m, MIN_HIT_DIST_M, f32::INFINITY)?;
        let hit = self.bvh.intersect_ray_filtered(&ray, |meta| {
            is_part_visible(
                &meta.level_id,
                meta.is_roof_or_ceiling,
                meta.z_min_m,
                meta.z_max_m,
                filter,
            )
        })?;
        let meta = self.bvh.part_meta_by_mesh_index(hit.part_index)?;
        let mut normal = hit.hit.geom_normal;
        if !hit.hit.front_face {
            normal = -normal;
        }
        let world_pos = ray.at(hit.hit.t);
        Some(PickHit {
            entity_id: meta.entity_id.clone(),
            entity_kind: meta.entity_kind.clone(),
            sub_part: meta.sub_part.clone(),
            world_pos_m: world_pos.to_array(),
            normal: normal.to_array(),
            distance_m: hit.hit.t,
        })
    }

    /// Convenience wrapper accepting raw `[f32; 3]` arrays in world **meters** for FFI callers.
    pub fn pick_ray_coords(
        &self,
        origin_m: [f32; 3],
        dir_m: [f32; 3],
        filter: &PickFilter,
    ) -> Option<PickHit> {
        self.pick_ray(Vec3::from_array(origin_m), Vec3::from_array(dir_m), filter)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::SceneState;
    use crate::mesher::build_scene_mesh_with_assets;
    use crate::scene_ir::SceneIR;

    fn sample_scene() -> BuiltSceneMesh {
        let json_payload = r#"{
            "schema_version": 1,
            "plan_center_in": [0.0, 0.0],
            "levels": [
                {"id": "lvl_0", "name": "Floor 1", "elevation_m": 0.0, "height_m": 2.7, "floor_thickness_m": 0.25},
                {"id": "lvl_1", "name": "Floor 2", "elevation_m": 2.95, "height_m": 2.5, "floor_thickness_m": 0.25}
            ],
            "walls": [
                {
                    "id": "wall_1",
                    "level_id": "lvl_0",
                    "segments": [{
                        "seg_index": 0,
                        "start_m": [-3.0, 0.0],
                        "end_m": [3.0, 0.0],
                        "thickness_m": 0.15,
                        "height_start_m": 2.7,
                        "height_end_m": 2.7,
                        "left_angle_rad": 0.0,
                        "right_angle_rad": 0.0,
                        "exterior": true,
                        "left_finish": "Drywall",
                        "right_finish": "Vinyl Siding",
                        "opening_cuts": [{
                            "opening_id": "door_1",
                            "x0_m": 2.5,
                            "x1_m": 3.4,
                            "z0_m": 0.0,
                            "z1_m": 2.1
                        }]
                    }]
                },
                {
                    "id": "wall_upper",
                    "level_id": "lvl_1",
                    "segments": [{
                        "seg_index": 0,
                        "start_m": [-2.0, 0.0],
                        "end_m": [2.0, 0.0],
                        "thickness_m": 0.15,
                        "height_start_m": 2.5,
                        "height_end_m": 2.5,
                        "left_angle_rad": 0.0,
                        "right_angle_rad": 0.0,
                        "exterior": true,
                        "left_finish": "Drywall",
                        "right_finish": "Vinyl Siding"
                    }]
                }
            ],
            "openings": [{
                "id": "door_1",
                "kind": "door",
                "host_wall_id": "wall_1",
                "host_seg_index": 0,
                "x_local_m": 2.5,
                "z_local_m": 0.0,
                "width_m": 0.9,
                "depth_m": 0.15,
                "height_m": 2.1,
                "style": "single",
                "swing": "left",
                "orientation": "inswing"
            }],
            "rooms": [{
                "id": "room_1",
                "level_id": "lvl_0",
                "name": "Living",
                "outer_m": [[-3.0, -3.0], [3.0, -3.0], [3.0, 3.0], [-3.0, 3.0]],
                "z_top_m": 0.0,
                "thickness_m": 0.25,
                "ceiling_z_m": 2.7
            }],
            "roofs": [{
                "id": "roof_1",
                "level_id": "lvl_0",
                "material": "asphalt_shingle",
                "thickness_m": 0.2,
                "facets": [{
                    "vertices_m": [[-3.5, -3.5, 3.0], [3.5, -3.5, 3.0], [3.5, 3.5, 3.0], [-3.5, 3.5, 3.0]],
                    "pitch_rise": 6.0
                }]
            }],
            "fixtures": [{
                "id": "fix_1",
                "level_id": "lvl_0",
                "symbol_type": "refrigerator",
                "category": "appliance",
                "loc_m": [0.0, -1.8, 0.0],
                "rot_z_rad": 0.0,
                "width_m": 0.9,
                "depth_m": 0.8,
                "height_m": 1.8,
                "has_countertop": false,
                "countertop_overhang_m": 0.0,
                "countertop_thickness_m": 0.0,
                "countertop_material": "",
                "has_backsplash": false
            }]
        }"#;
        let scene: SceneIR = serde_json::from_str(json_payload).unwrap();
        let mut state = SceneState::new();
        state.load_scene(scene).unwrap();
        build_scene_mesh_with_assets(&state, None)
    }

    #[test]
    fn pick_wall_left_and_right_faces() {
        let mesh = sample_scene();
        let picker = ScenePicker::from_mesh(&mesh);
        let filter = PickFilter::default();

        // Wall goes from (-3, 0) to (+3, 0): d=(1,0), n=(0,1). RightFace faces +n (+Y), LeftFace faces -n (-Y).
        let hit_right = picker
            .pick_ray(
                Vec3::new(-1.5, 2.0, 1.4),
                Vec3::new(0.0, -1.0, 0.0),
                &filter,
            )
            .expect("should hit wall RightFace");
        assert_eq!(hit_right.entity_id, "wall_1");
        assert_eq!(hit_right.entity_kind, "wall");
        assert_eq!(hit_right.sub_part, "RightFace");
        assert!(hit_right.normal[1] > 0.9);

        let hit_left = picker
            .pick_ray(
                Vec3::new(-1.5, -2.0, 1.4),
                Vec3::new(0.0, 1.0, 0.0),
                &filter,
            )
            .expect("should hit wall LeftFace");
        assert_eq!(hit_left.entity_id, "wall_1");
        assert_eq!(hit_left.entity_kind, "wall");
        assert_eq!(hit_left.sub_part, "LeftFace");
        assert!(hit_left.normal[1] < -0.9);
    }

    #[test]
    fn pick_opening_and_fixture_and_visibility_filter() {
        let mesh = sample_scene();
        let picker = ScenePicker::from_mesh(&mesh);
        let filter = PickFilter::default();

        // Door sits around x in [-0.5, +0.4], y = 0.0
        let hit_door = picker
            .pick_ray(Vec3::new(0.0, 2.0, 1.0), Vec3::new(0.0, -1.0, 0.0), &filter)
            .expect("should hit door leaf/frame");
        assert_eq!(hit_door.entity_id, "door_1");
        assert_eq!(hit_door.entity_kind, "opening");

        // Refrigerator sits at (0.0, -1.8, 0..1.8)
        let hit_fx = picker
            .pick_ray(Vec3::new(0.0, -4.0, 0.9), Vec3::new(0.0, 1.0, 0.0), &filter)
            .expect("should hit fixture");
        assert_eq!(hit_fx.entity_id, "fix_1");
        assert_eq!(hit_fx.entity_kind, "fixture");

        // Looking straight down from above hits roof when hide_roofs=false, and floor when hide_roofs=true.
        let hit_roof = picker
            .pick_ray(Vec3::new(1.5, 1.5, 8.0), Vec3::new(0.0, 0.0, -1.0), &filter)
            .expect("should hit roof");
        assert_eq!(hit_roof.entity_id, "roof_1");
        assert_eq!(hit_roof.entity_kind, "roof");

        let hide_filter = PickFilter {
            hide_roofs: true,
            dollhouse_level_id: Some("lvl_0".to_string()),
            level_cutoff_z_m: Some(2.7),
        };
        let hit_floor = picker
            .pick_ray(
                Vec3::new(1.5, 1.5, 8.0),
                Vec3::new(0.0, 0.0, -1.0),
                &hide_filter,
            )
            .expect("should bypass roof and hit room floor");
        assert_eq!(hit_floor.entity_id, "room_1");
        assert_eq!(hit_floor.entity_kind, "room");
        assert_eq!(hit_floor.sub_part, "Floor");
    }

    #[test]
    fn picker_matches_brute_force_across_fan_of_rays() {
        let mesh = sample_scene();
        let picker = ScenePicker::from_mesh(&mesh);
        let filter = PickFilter::default();

        for ix in -2..=2 {
            for iy in -2..=2 {
                let target = Vec3::new(ix as f32 * 0.8, iy as f32 * 0.8, 0.8);
                let origin = Vec3::new(0.5, -5.0, 2.2);
                let dir = (target - origin).normalize();
                let ray = Ray::with_bounds(origin, dir, MIN_HIT_DIST_M, f32::INFINITY).unwrap();
                let bf = crate::bvh::brute_force_intersect_scene(&mesh, &ray);
                let picked = picker.pick_ray(origin, dir, &filter);
                match (picked, bf) {
                    (Some(p), Some(b)) => {
                        assert!((p.distance_m - b.hit.t).abs() < 1e-3);
                        assert_eq!(p.entity_id, mesh.parts()[b.part_index].entity_id);
                        assert!(Vec3::from_array(p.normal).dot(dir) <= 1e-4);
                    }
                    (None, None) => {}
                    _ => panic!("ScenePicker diverged from brute-force intersection"),
                }
            }
        }
    }
}
