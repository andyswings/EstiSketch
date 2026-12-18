//! Shared Surface Area Heuristic (SAH) Bounding Volume Hierarchy (BVH) acceleration.
//!
//! Provides a 32-byte linear BVH (`LinearBvh`), triangle-mesh BLAS (`MeshBvh`),
//! two-level scene accelerator (`SceneBvh`), instanced TLAS (`InstanceTlas`), and
//! deterministic benchmark/verification helpers for picking and CPU path tracing.
//!
//! All coordinates, bounds, and ray distances use **meters** in right-handed
//! **Z-up** world space.

use std::time::Instant;

use glam::{Mat4, Vec3};
use serde::{Deserialize, Serialize};

use crate::assets::{LoadedGlbAsset, LoadedGlbPrimitive};
use crate::mesh::{BuiltSceneMesh, MeshPart, Vertex};

/// Default minimum ray intersection distance in **meters** to prevent self-intersection.
pub const DEFAULT_RAY_T_MIN: f32 = 1e-4;

const SAH_BINS: usize = 12;
const LEAF_MAX_PRIMS: usize = 4;
const MAX_BVH_DEPTH: usize = 48;
const TRAVERSAL_STACK_SIZE: usize = 64;
const TRAVERSAL_COST: f32 = 1.0;
const INTERSECT_COST: f32 = 1.5;
const RAY_EPSILON: f32 = 1e-6;

/// Compute a NaN-free reciprocal ray direction for slab AABB intersection.
///
/// Zero or near-zero components (`|v| < 1e-12`) are mapped to `±1e12` preserving
/// sign so `0.0 * inf` NaN traps never occur on axis-aligned rays lying on a slab.
#[inline]
pub fn safe_inv_dir(dir: Vec3) -> Vec3 {
    let inv = |v: f32| {
        if v.abs() >= 1e-12 {
            1.0 / v
        } else {
            1e12_f32.copysign(v)
        }
    };
    Vec3::new(inv(dir.x), inv(dir.y), inv(dir.z))
}

/// Axis-aligned bounding box in **meters** (Z-up world or local space).
#[derive(Copy, Clone, Debug, PartialEq)]
pub struct Aabb {
    /// Minimum corner `[x, y, z]` in **meters**.
    pub min: Vec3,
    /// Maximum corner `[x, y, z]` in **meters**.
    pub max: Vec3,
}

impl Default for Aabb {
    fn default() -> Self {
        Self::empty()
    }
}

impl Aabb {
    /// Create an inverted empty bounding box ready for [`Aabb::expand_point`].
    #[inline]
    pub fn empty() -> Self {
        Self {
            min: Vec3::splat(f32::INFINITY),
            max: Vec3::splat(f32::NEG_INFINITY),
        }
    }

    /// Construct an [`Aabb`] enclosing a slice of 3D points in **meters**.
    pub fn from_points(points: &[Vec3]) -> Self {
        let mut bounds = Self::empty();
        for &p in points {
            bounds.expand_point(p);
        }
        bounds
    }

    /// Expand this box in place to enclose `p` (in **meters**).
    #[inline]
    pub fn expand_point(&mut self, p: Vec3) {
        self.min = self.min.min(p);
        self.max = self.max.max(p);
    }

    /// Expand this box in place to enclose `other`.
    #[inline]
    pub fn expand_aabb(&mut self, other: &Self) {
        self.min = self.min.min(other.min);
        self.max = self.max.max(other.max);
    }

    /// Return true when `min <= max` along every axis and all coordinates are finite.
    #[inline]
    pub fn is_valid(&self) -> bool {
        self.min.is_finite()
            && self.max.is_finite()
            && self.min.x <= self.max.x
            && self.min.y <= self.max.y
            && self.min.z <= self.max.z
    }

    /// Geometric center of the bounding box in **meters**.
    #[inline]
    pub fn centroid(&self) -> Vec3 {
        0.5 * (self.min + self.max)
    }

    /// Box extents `[dx, dy, dz]` in **meters** (clamped `>= 0`).
    #[inline]
    pub fn extent(&self) -> Vec3 {
        (self.max - self.min).max(Vec3::ZERO)
    }

    /// Index (`0 = X`, `1 = Y`, `2 = Z`) of the longest box axis.
    #[inline]
    pub fn longest_axis(&self) -> usize {
        let e = self.extent();
        if e.x >= e.y && e.x >= e.z {
            0
        } else if e.y >= e.z {
            1
        } else {
            2
        }
    }

    /// Half of the surface area (`dx*dy + dy*dz + dz*dx`) in **square meters**.
    #[inline]
    pub fn half_area(&self) -> f32 {
        if !self.is_valid() {
            return 0.0;
        }
        let e = self.extent();
        e.x * e.y + e.y * e.z + e.z * e.x
    }

    /// Full surface area in **square meters**.
    #[inline]
    pub fn surface_area(&self) -> f32 {
        2.0 * self.half_area()
    }

    /// Transform all 8 corners of this box by `m` and return the enclosing world [`Aabb`].
    pub fn transform(&self, m: Mat4) -> Self {
        if !self.is_valid() {
            return Self::empty();
        }
        let xs = [self.min.x, self.max.x];
        let ys = [self.min.y, self.max.y];
        let zs = [self.min.z, self.max.z];
        let mut out = Self::empty();
        for &x in &xs {
            for &y in &ys {
                for &z in &zs {
                    out.expand_point(m.transform_point3(Vec3::new(x, y, z)));
                }
            }
        }
        out
    }

    /// Slab ray-box intersection test returning entry distance `t` in `[t_min, t_max]`.
    #[inline]
    pub fn intersect_ray(
        &self,
        origin: Vec3,
        inv_dir: Vec3,
        t_min: f32,
        t_max: f32,
    ) -> Option<f32> {
        let t0 = (self.min - origin) * inv_dir;
        let t1 = (self.max - origin) * inv_dir;
        let tmin_v = t0.min(t1);
        let tmax_v = t0.max(t1);
        let entry = tmin_v.x.max(tmin_v.y).max(tmin_v.z).max(t_min);
        let exit = tmax_v.x.min(tmax_v.y).min(tmax_v.z).min(t_max);
        if exit >= entry {
            Some(entry)
        } else {
            None
        }
    }
}

/// Ray in world or local **meters** with precomputed reciprocal direction.
#[derive(Copy, Clone, Debug)]
pub struct Ray {
    /// Ray origin `[x, y, z]` in **meters**.
    pub origin: Vec3,
    /// Unit ray direction vector.
    pub dir: Vec3,
    /// Safe reciprocal direction (`safe_inv_dir(dir)`).
    pub inv_dir: Vec3,
    /// Minimum valid intersection distance along `dir` in **meters**.
    pub t_min: f32,
    /// Maximum valid intersection distance along `dir` in **meters**.
    pub t_max: f32,
}

impl Ray {
    /// Construct a normalized ray with default `[DEFAULT_RAY_T_MIN, f32::INFINITY]` bounds.
    ///
    /// Returns `None` if `dir` has near-zero length (`<= 1e-8`) or non-finite components.
    pub fn new(origin: Vec3, dir: Vec3) -> Option<Self> {
        Self::with_bounds(origin, dir, DEFAULT_RAY_T_MIN, f32::INFINITY)
    }

    /// Construct a normalized ray with explicit `[t_min, t_max]` bounds in **meters**.
    ///
    /// Returns `None` if `dir` cannot be normalized or `origin` is non-finite.
    pub fn with_bounds(origin: Vec3, dir: Vec3, t_min: f32, t_max: f32) -> Option<Self> {
        if !origin.is_finite() || !dir.is_finite() || t_max < t_min {
            return None;
        }
        let len_sq = dir.length_squared();
        if len_sq <= 1e-16 {
            return None;
        }
        let unit_dir = dir / len_sq.sqrt();
        Some(Self::from_normalized(origin, unit_dir, t_min, t_max))
    }

    /// Construct a ray from an already-normalized `dir` vector.
    #[inline]
    pub fn from_normalized(origin: Vec3, dir: Vec3, t_min: f32, t_max: f32) -> Self {
        Self {
            origin,
            dir,
            inv_dir: safe_inv_dir(dir),
            t_min,
            t_max,
        }
    }

    /// Evaluate the 3D point along the ray at distance `t` **meters**.
    #[inline]
    pub fn at(&self, t: f32) -> Vec3 {
        self.origin + self.dir * t
    }
}

/// Compact 32-byte linear BVH node (`count == 0` internal, `count > 0` leaf).
#[repr(C)]
#[derive(Copy, Clone, Debug, Default, PartialEq)]
pub struct BvhNode {
    /// Minimum AABB corner `[x, y, z]` in **meters**.
    pub bounds_min: [f32; 3],
    /// Left child node index when `count == 0` (right child is `first_or_left + 1`),
    /// or starting offset into `prim_indices` when `count > 0`.
    pub first_or_left: u32,
    /// Maximum AABB corner `[x, y, z]` in **meters**.
    pub bounds_max: [f32; 3],
    /// Number of primitives in this leaf, or `0` for internal nodes.
    pub count: u32,
}

impl BvhNode {
    #[inline]
    fn aabb(&self) -> Aabb {
        Aabb {
            min: Vec3::from_array(self.bounds_min),
            max: Vec3::from_array(self.bounds_max),
        }
    }

    #[inline]
    fn is_leaf(&self) -> bool {
        self.count > 0
    }
}

/// Structural metrics summarizing a compiled [`LinearBvh`].
#[derive(Copy, Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
pub struct BvhStats {
    /// Total nodes (`internal + leaf`) in the BVH array.
    pub node_count: usize,
    /// Number of leaf nodes.
    pub leaf_count: usize,
    /// Number of indexed primitives.
    pub primitive_count: usize,
    /// Maximum tree depth (root has depth `1` when non-empty).
    pub max_depth: usize,
    /// Mean number of primitives per leaf node.
    pub avg_leaf_size: f32,
}

/// Binned Surface Area Heuristic (SAH) linear BVH over indexed bounding boxes.
#[derive(Clone, Debug, Default)]
pub struct LinearBvh {
    nodes: Vec<BvhNode>,
    prim_indices: Vec<u32>,
    max_depth: usize,
}

impl LinearBvh {
    /// Build a binned-SAH BVH over `prim_bounds` and `prim_centroids` (in **meters**).
    ///
    /// Returns an empty BVH when `prim_bounds` is empty or lengths differ.
    pub fn build(prim_bounds: &[Aabb], prim_centroids: &[Vec3]) -> Self {
        let count = prim_bounds.len();
        if count == 0 || prim_centroids.len() != count {
            return Self::default();
        }

        let mut prim_indices: Vec<u32> = (0..count as u32).collect();
        let mut nodes = Vec::with_capacity((count * 2).max(1));
        nodes.push(BvhNode::default());

        let mut max_depth = 1usize;
        build_linear_node(
            prim_bounds,
            prim_centroids,
            &mut prim_indices,
            0,
            0,
            count,
            1,
            &mut nodes,
            &mut max_depth,
        );

        Self {
            nodes,
            prim_indices,
            max_depth,
        }
    }

    /// Return true when the BVH contains no primitives.
    pub fn is_empty(&self) -> bool {
        self.nodes.is_empty() || self.prim_indices.is_empty()
    }

    /// Return the root bounding box in **meters**, or `None` if empty.
    pub fn bounds(&self) -> Option<Aabb> {
        self.nodes.first().map(BvhNode::aabb)
    }

    /// Read-only slice of packed 32-byte BVH nodes.
    pub fn nodes(&self) -> &[BvhNode] {
        &self.nodes
    }

    /// Read-only slice of reordered primitive indices referenced by leaf nodes.
    pub fn primitive_indices(&self) -> &[u32] {
        &self.prim_indices
    }

    /// Compute structural statistics for diagnostics and benchmarking.
    pub fn stats(&self) -> BvhStats {
        if self.is_empty() {
            return BvhStats::default();
        }
        let leaf_count = self.nodes.iter().filter(|n| n.is_leaf()).count();
        let avg_leaf_size = if leaf_count > 0 {
            self.prim_indices.len() as f32 / leaf_count as f32
        } else {
            0.0
        };
        BvhStats {
            node_count: self.nodes.len(),
            leaf_count,
            primitive_count: self.prim_indices.len(),
            max_depth: self.max_depth,
            avg_leaf_size,
        }
    }

    /// Ordered front-to-back traversal for closest-hit queries.
    ///
    /// `visit_prim(prim_index, current_best_t)` must return the tightened `best_t`
    /// (<= `current_best_t`) if an intersection closer than `current_best_t` was found.
    pub fn traverse_closest<F>(&self, ray: &Ray, mut visit_prim: F) -> f32
    where
        F: FnMut(u32, f32) -> f32,
    {
        let Some(root) = self.nodes.first() else {
            return ray.t_max;
        };
        let mut best_t = ray.t_max;
        let Some(root_t) = root
            .aabb()
            .intersect_ray(ray.origin, ray.inv_dir, ray.t_min, best_t)
        else {
            return best_t;
        };

        let mut stack = [(0u32, 0.0f32); TRAVERSAL_STACK_SIZE];
        let mut sp = 1usize;
        stack[0] = (0, root_t);

        while sp > 0 {
            sp -= 1;
            let (node_idx, entry_t) = stack[sp];
            if entry_t > best_t {
                continue;
            }
            let node = &self.nodes[node_idx as usize];
            if node.is_leaf() {
                let start = node.first_or_left as usize;
                let end = start + node.count as usize;
                for &prim_idx in &self.prim_indices[start..end] {
                    let next_t = visit_prim(prim_idx, best_t);
                    if next_t < best_t {
                        best_t = next_t;
                    }
                }
            } else {
                let left_idx = node.first_or_left;
                let right_idx = left_idx + 1;
                let left_t = self.nodes[left_idx as usize].aabb().intersect_ray(
                    ray.origin,
                    ray.inv_dir,
                    ray.t_min,
                    best_t,
                );
                let right_t = self.nodes[right_idx as usize].aabb().intersect_ray(
                    ray.origin,
                    ray.inv_dir,
                    ray.t_min,
                    best_t,
                );
                match (left_t, right_t) {
                    (Some(lt), Some(rt)) => {
                        if sp + 2 <= stack.len() {
                            if lt <= rt {
                                stack[sp] = (right_idx, rt);
                                stack[sp + 1] = (left_idx, lt);
                            } else {
                                stack[sp] = (left_idx, lt);
                                stack[sp + 1] = (right_idx, rt);
                            }
                            sp += 2;
                        }
                    }
                    (Some(lt), None) => {
                        if sp < stack.len() {
                            stack[sp] = (left_idx, lt);
                            sp += 1;
                        }
                    }
                    (None, Some(rt)) => {
                        if sp < stack.len() {
                            stack[sp] = (right_idx, rt);
                            sp += 1;
                        }
                    }
                    (None, None) => {}
                }
            }
        }

        best_t
    }

    /// Traversal for shadow/any-hit queries without distance tightening on miss/continue.
    ///
    /// Stops immediately and returns `true` when `visit_prim(prim_index)` returns `true`.
    pub fn traverse_any<F>(&self, ray: &Ray, mut visit_prim: F) -> bool
    where
        F: FnMut(u32) -> bool,
    {
        let Some(root) = self.nodes.first() else {
            return false;
        };
        if root
            .aabb()
            .intersect_ray(ray.origin, ray.inv_dir, ray.t_min, ray.t_max)
            .is_none()
        {
            return false;
        }

        let mut stack = [0u32; TRAVERSAL_STACK_SIZE];
        let mut sp = 1usize;
        stack[0] = 0;

        while sp > 0 {
            sp -= 1;
            let node = &self.nodes[stack[sp] as usize];
            if node.is_leaf() {
                let start = node.first_or_left as usize;
                let end = start + node.count as usize;
                for &prim_idx in &self.prim_indices[start..end] {
                    if visit_prim(prim_idx) {
                        return true;
                    }
                }
            } else {
                let left_idx = node.first_or_left;
                let right_idx = left_idx + 1;
                if self.nodes[left_idx as usize]
                    .aabb()
                    .intersect_ray(ray.origin, ray.inv_dir, ray.t_min, ray.t_max)
                    .is_some()
                    && sp < stack.len()
                {
                    stack[sp] = left_idx;
                    sp += 1;
                }
                if self.nodes[right_idx as usize]
                    .aabb()
                    .intersect_ray(ray.origin, ray.inv_dir, ray.t_min, ray.t_max)
                    .is_some()
                    && sp < stack.len()
                {
                    stack[sp] = right_idx;
                    sp += 1;
                }
            }
        }

        false
    }
}

#[allow(clippy::too_many_arguments)]
fn build_linear_node(
    prim_bounds: &[Aabb],
    prim_centroids: &[Vec3],
    prim_indices: &mut [u32],
    node_idx: usize,
    start: usize,
    end: usize,
    depth: usize,
    nodes: &mut Vec<BvhNode>,
    max_depth: &mut usize,
) {
    *max_depth = (*max_depth).max(depth);

    let mut bounds = Aabb::empty();
    let mut centroid_bounds = Aabb::empty();
    for &idx in &prim_indices[start..end] {
        let p = idx as usize;
        bounds.expand_aabb(&prim_bounds[p]);
        centroid_bounds.expand_point(prim_centroids[p]);
    }

    let count = end - start;
    if count <= LEAF_MAX_PRIMS || depth >= MAX_BVH_DEPTH {
        nodes[node_idx] = BvhNode {
            bounds_min: bounds.min.to_array(),
            first_or_left: start as u32,
            bounds_max: bounds.max.to_array(),
            count: count as u32,
        };
        return;
    }

    let parent_half_area = bounds.half_area();
    if parent_half_area <= 1e-12 {
        nodes[node_idx] = BvhNode {
            bounds_min: bounds.min.to_array(),
            first_or_left: start as u32,
            bounds_max: bounds.max.to_array(),
            count: count as u32,
        };
        return;
    }

    let mut best_cost = f32::INFINITY;
    let mut best_axis: Option<usize> = None;
    let mut best_split_bin = 0usize;
    let mut best_c_min = 0.0f32;
    let mut best_k1 = 0.0f32;

    for axis in 0..3 {
        let c_min = centroid_bounds.min[axis];
        let c_max = centroid_bounds.max[axis];
        let extent = c_max - c_min;
        if extent <= 1e-6 {
            continue;
        }

        let mut bin_bounds = [Aabb::empty(); SAH_BINS];
        let mut bin_counts = [0usize; SAH_BINS];
        let k1 = SAH_BINS as f32 / extent;

        for &idx in &prim_indices[start..end] {
            let p = idx as usize;
            let raw_bin = ((prim_centroids[p][axis] - c_min) * k1) as usize;
            let b = raw_bin.min(SAH_BINS - 1);
            bin_bounds[b].expand_aabb(&prim_bounds[p]);
            bin_counts[b] += 1;
        }

        let mut left_area = [0.0f32; SAH_BINS - 1];
        let mut left_count = [0usize; SAH_BINS - 1];
        let mut right_area = [0.0f32; SAH_BINS - 1];
        let mut right_count = [0usize; SAH_BINS - 1];

        let mut cur_left_box = Aabb::empty();
        let mut cur_left_cnt = 0usize;
        for i in 0..(SAH_BINS - 1) {
            if bin_counts[i] > 0 {
                cur_left_box.expand_aabb(&bin_bounds[i]);
                cur_left_cnt += bin_counts[i];
            }
            left_area[i] = cur_left_box.half_area();
            left_count[i] = cur_left_cnt;
        }

        let mut cur_right_box = Aabb::empty();
        let mut cur_right_cnt = 0usize;
        for i in (1..SAH_BINS).rev() {
            if bin_counts[i] > 0 {
                cur_right_box.expand_aabb(&bin_bounds[i]);
                cur_right_cnt += bin_counts[i];
            }
            right_area[i - 1] = cur_right_box.half_area();
            right_count[i - 1] = cur_right_cnt;
        }

        for i in 0..(SAH_BINS - 1) {
            if left_count[i] == 0 || right_count[i] == 0 {
                continue;
            }
            let cost = TRAVERSAL_COST
                + INTERSECT_COST
                    * (left_count[i] as f32 * left_area[i] + right_count[i] as f32 * right_area[i])
                    / parent_half_area;
            if cost < best_cost {
                best_cost = cost;
                best_axis = Some(axis);
                best_split_bin = i;
                best_c_min = c_min;
                best_k1 = k1;
            }
        }
    }

    let leaf_cost = INTERSECT_COST * (count as f32);
    let Some(split_axis) = best_axis else {
        nodes[node_idx] = BvhNode {
            bounds_min: bounds.min.to_array(),
            first_or_left: start as u32,
            bounds_max: bounds.max.to_array(),
            count: count as u32,
        };
        return;
    };

    if count <= 8 && best_cost >= leaf_cost {
        nodes[node_idx] = BvhNode {
            bounds_min: bounds.min.to_array(),
            first_or_left: start as u32,
            bounds_max: bounds.max.to_array(),
            count: count as u32,
        };
        return;
    }

    let slice = &mut prim_indices[start..end];
    let mut split_local = 0usize;
    for i in 0..slice.len() {
        let p = slice[i] as usize;
        let raw_bin = ((prim_centroids[p][split_axis] - best_c_min) * best_k1) as usize;
        let b = raw_bin.min(SAH_BINS - 1);
        if b <= best_split_bin {
            slice.swap(i, split_local);
            split_local += 1;
        }
    }

    if split_local == 0 || split_local == count {
        let fallback_axis = centroid_bounds.longest_axis();
        let half = count / 2;
        slice.select_nth_unstable_by(half, |&a, &b| {
            prim_centroids[a as usize][fallback_axis]
                .total_cmp(&prim_centroids[b as usize][fallback_axis])
        });
        split_local = half;
    }

    let mid = start + split_local;
    let left_idx = nodes.len();
    nodes.push(BvhNode::default());
    nodes.push(BvhNode::default());
    nodes[node_idx] = BvhNode {
        bounds_min: bounds.min.to_array(),
        first_or_left: left_idx as u32,
        bounds_max: bounds.max.to_array(),
        count: 0,
    };

    build_linear_node(
        prim_bounds,
        prim_centroids,
        prim_indices,
        left_idx,
        start,
        mid,
        depth + 1,
        nodes,
        max_depth,
    );
    build_linear_node(
        prim_bounds,
        prim_centroids,
        prim_indices,
        left_idx + 1,
        mid,
        end,
        depth + 1,
        nodes,
        max_depth,
    );
}

/// Closest or any-hit triangle intersection record in **meters**.
#[derive(Copy, Clone, Debug, PartialEq)]
pub struct TriangleHit {
    /// Distance from ray origin along `ray.dir` in **meters**.
    pub t: f32,
    /// Barycentric coordinate `u` corresponding to `v1` (`w0 = 1 - u - v`).
    pub u: f32,
    /// Barycentric coordinate `v` corresponding to `v2`.
    pub v: f32,
    /// Original triangle index (`indices[tri_index * 3 .. tri_index * 3 + 3]`).
    pub tri_index: u32,
    /// Unflipped unit geometric face normal `(v1 - v0).cross(v2 - v0).normalize()`.
    pub geom_normal: Vec3,
    /// True when the ray hit the front face (`geom_normal.dot(ray.dir) < 0.0`).
    pub front_face: bool,
}

/// Two-sided Möller–Trumbore ray-triangle intersection in **meters**.
///
/// Returns `Some((t, u, v, geom_normal, front_face))` when `t` lies inside `[t_min, t_max]`,
/// where `geom_normal` preserves CCW winding and `front_face` indicates whether the ray
/// entered from the front side.
#[inline]
pub fn intersect_triangle_two_sided(
    origin: Vec3,
    dir: Vec3,
    t_min: f32,
    t_max: f32,
    v0: Vec3,
    v1: Vec3,
    v2: Vec3,
) -> Option<(f32, f32, f32, Vec3, bool)> {
    let e1 = v1 - v0;
    let e2 = v2 - v0;
    let h = dir.cross(e2);
    let a = e1.dot(h);
    if a.abs() <= RAY_EPSILON {
        return None;
    }
    let f = 1.0 / a;
    let s = origin - v0;
    let u = f * s.dot(h);
    if !(0.0..=1.0).contains(&u) {
        return None;
    }
    let q = s.cross(e1);
    let v = f * dir.dot(q);
    if v < 0.0 || u + v > 1.0 {
        return None;
    }
    let t = f * e2.dot(q);
    if t < t_min || t > t_max {
        return None;
    }
    let geom_normal = e1.cross(e2).normalize_or_zero();
    let front_face = geom_normal.dot(dir) < 0.0;
    Some((t, u, v, geom_normal, front_face))
}

#[derive(Copy, Clone, Debug)]
struct BvhTriangle {
    v0: Vec3,
    v1: Vec3,
    v2: Vec3,
    tri_index: u32,
}

/// Bottom-Level Acceleration Structure (BLAS) over one triangle mesh in **meters**.
#[derive(Clone, Debug, Default)]
pub struct MeshBvh {
    triangles: Vec<BvhTriangle>,
    bvh: LinearBvh,
    bounds: Aabb,
}

impl MeshBvh {
    /// Build a SAH BVH over indexed triangle mesh buffers (`vertices`, `indices`) in **meters**.
    ///
    /// Out-of-bounds or degenerate zero-area triangles are skipped while preserving each
    /// retained triangle's original `tri_index`. Returns `None` when no valid triangles remain.
    pub fn from_mesh(vertices: &[Vertex], indices: &[u32]) -> Option<Self> {
        if vertices.is_empty() || indices.len() < 3 {
            return None;
        }
        let tri_triples = indices.as_chunks::<3>().0;
        let mut triangles = Vec::with_capacity(tri_triples.len());
        let mut prim_bounds = Vec::with_capacity(tri_triples.len());
        let mut prim_centroids = Vec::with_capacity(tri_triples.len());
        let mut total_bounds = Aabb::empty();

        for (tri_idx, &[i0, i1, i2]) in tri_triples.iter().enumerate() {
            let (Some(a), Some(b), Some(c)) = (
                vertices.get(i0 as usize),
                vertices.get(i1 as usize),
                vertices.get(i2 as usize),
            ) else {
                continue;
            };
            let v0 = Vec3::from_array(a.pos);
            let v1 = Vec3::from_array(b.pos);
            let v2 = Vec3::from_array(c.pos);
            if !v0.is_finite() || !v1.is_finite() || !v2.is_finite() {
                continue;
            }
            if (v1 - v0).cross(v2 - v0).length_squared() <= 1e-12 {
                continue;
            }
            let mut tb = Aabb::empty();
            tb.expand_point(v0);
            tb.expand_point(v1);
            tb.expand_point(v2);
            total_bounds.expand_aabb(&tb);
            prim_bounds.push(tb);
            prim_centroids.push((v0 + v1 + v2) * (1.0 / 3.0));
            triangles.push(BvhTriangle {
                v0,
                v1,
                v2,
                tri_index: tri_idx as u32,
            });
        }

        if triangles.is_empty() {
            return None;
        }

        let bvh = LinearBvh::build(&prim_bounds, &prim_centroids);
        Some(Self {
            triangles,
            bvh,
            bounds: total_bounds,
        })
    }

    /// Build a BLAS from a compiled [`MeshPart`].
    pub fn from_part(part: &MeshPart) -> Option<Self> {
        Self::from_mesh(part.vertices(), part.indices())
    }

    /// Build a BLAS from a loaded `.glb` / `.obj` [`LoadedGlbPrimitive`].
    pub fn from_glb_primitive(prim: &LoadedGlbPrimitive) -> Option<Self> {
        Self::from_mesh(prim.vertices(), prim.indices())
    }

    /// Enclosing AABB in **meters**.
    pub fn bounds(&self) -> Aabb {
        self.bounds
    }

    /// Number of valid triangles indexed by this BLAS.
    pub fn triangle_count(&self) -> usize {
        self.triangles.len()
    }

    /// Structural BVH statistics for this BLAS.
    pub fn stats(&self) -> BvhStats {
        self.bvh.stats()
    }

    /// Trace `ray` and return the closest [`TriangleHit`] within `[ray.t_min, ray.t_max]`.
    pub fn intersect_ray(&self, ray: &Ray) -> Option<TriangleHit> {
        let mut best_hit: Option<TriangleHit> = None;
        self.bvh.traverse_closest(ray, |prim_idx, best_t| {
            let tri = &self.triangles[prim_idx as usize];
            if let Some((t, u, v, geom_normal, front_face)) = intersect_triangle_two_sided(
                ray.origin, ray.dir, ray.t_min, best_t, tri.v0, tri.v1, tri.v2,
            ) {
                if t < best_t {
                    best_hit = Some(TriangleHit {
                        t,
                        u,
                        v,
                        tri_index: tri.tri_index,
                        geom_normal,
                        front_face,
                    });
                    return t;
                }
            }
            best_t
        });
        best_hit
    }

    /// Return `true` if any triangle intersects `ray` within `[ray.t_min, ray.t_max]`.
    pub fn occluded(&self, ray: &Ray) -> bool {
        self.bvh.traverse_any(ray, |prim_idx| {
            let tri = &self.triangles[prim_idx as usize];
            intersect_triangle_two_sided(
                ray.origin, ray.dir, ray.t_min, ray.t_max, tri.v0, tri.v1, tri.v2,
            )
            .is_some()
        })
    }

    /// Visit triangles intersecting `ray` in `[ray.t_min, ray.t_max]` until `on_hit` returns `true`.
    pub fn any_hit(&self, ray: &Ray, mut on_hit: impl FnMut(TriangleHit) -> bool) -> bool {
        self.bvh.traverse_any(ray, |prim_idx| {
            let tri = &self.triangles[prim_idx as usize];
            if let Some((t, u, v, geom_normal, front_face)) = intersect_triangle_two_sided(
                ray.origin, ray.dir, ray.t_min, ray.t_max, tri.v0, tri.v1, tri.v2,
            ) {
                on_hit(TriangleHit {
                    t,
                    u,
                    v,
                    tri_index: tri.tri_index,
                    geom_normal,
                    front_face,
                })
            } else {
                false
            }
        })
    }
}

/// Build one `(primitive_index, MeshBvh)` BLAS per valid primitive in a [`LoadedGlbAsset`].
pub fn build_glb_asset_bvhs(asset: &LoadedGlbAsset) -> Vec<(usize, MeshBvh)> {
    asset
        .primitives
        .iter()
        .enumerate()
        .filter_map(|(idx, prim)| MeshBvh::from_glb_primitive(prim).map(|bvh| (idx, bvh)))
        .collect()
}

/// Per-part metadata stored in [`SceneBvh`] for visibility filtering and entity lookup.
#[derive(Clone, Debug)]
pub struct ScenePartMeta {
    /// Index of the part inside [`BuiltSceneMesh::parts`].
    pub part_index: usize,
    /// Source `SceneIR` entity identifier.
    pub entity_id: String,
    /// Entity category (`"wall"`, `"opening"`, `"room"`, `"roof"`, `"fixture"`, etc.).
    pub entity_kind: String,
    /// Level identifier for Dollhouse level filtering.
    pub level_id: String,
    /// Mesh sub-part label (`"LeftFace"`, `"Glass"`, `"Floor"`, etc.).
    pub sub_part: String,
    /// True for roofs and ceiling plates hidden by Auto-Hide Roofs.
    pub is_roof_or_ceiling: bool,
    /// True for structural wall faces.
    pub is_wall: bool,
    /// Minimum Z elevation in **meters**.
    pub z_min_m: f32,
    /// Maximum Z elevation in **meters**.
    pub z_max_m: f32,
    /// Tight world-space AABB in **meters**.
    pub bounds: Aabb,
}

#[derive(Clone, Debug)]
struct ScenePartEntry {
    meta: ScenePartMeta,
    blas: MeshBvh,
}

/// Closest or any-hit intersection against a [`SceneBvh`].
#[derive(Copy, Clone, Debug, PartialEq)]
pub struct SceneHit {
    /// Index of the hit part inside [`BuiltSceneMesh::parts`].
    pub part_index: usize,
    /// Local triangle intersection parameters.
    pub hit: TriangleHit,
}

/// Interpolated surface attributes at a [`SceneHit`] in **meters**.
#[derive(Copy, Clone, Debug, PartialEq)]
pub struct InterpolatedHit {
    /// Interpolated world-space position `[x, y, z]` in **meters**.
    pub world_pos: Vec3,
    /// Smooth interpolated unit shading normal (falls back to geometric normal if degenerate).
    pub shading_normal: Vec3,
    /// Interpolated planar texture coordinates `[u, v]`.
    pub uv: [f32; 2],
    /// Unit surface tangent aligned with `+u` and orthogonalized against `shading_normal`.
    pub tangent: Vec3,
    /// Unit surface bitangent aligned with `+v` and orthogonal to `(shading_normal, tangent)`.
    pub bitangent: Vec3,
}

fn fallback_tangent_frame(n: Vec3) -> (Vec3, Vec3) {
    let up = if n.z.abs() < 0.999 { Vec3::Z } else { Vec3::X };
    let tangent = up.cross(n).normalize();
    let bitangent = n.cross(tangent);
    (tangent, bitangent)
}

/// Interpolate vertex position, smooth normal, UVs, and tangent frame at `hit` on `mesh`.
pub fn interpolate_scene_hit(mesh: &BuiltSceneMesh, hit: &SceneHit) -> Option<InterpolatedHit> {
    let part = mesh.parts().get(hit.part_index)?;
    let [v0, v1, v2] = part.triangle_vertices(hit.hit.tri_index as usize)?;
    let u = hit.hit.u;
    let v = hit.hit.v;
    let w0 = 1.0 - u - v;

    let p0 = Vec3::from_array(v0.pos);
    let p1 = Vec3::from_array(v1.pos);
    let p2 = Vec3::from_array(v2.pos);
    let world_pos = p0 * w0 + p1 * u + p2 * v;

    let n0 = Vec3::from_array(v0.normal);
    let n1 = Vec3::from_array(v1.normal);
    let n2 = Vec3::from_array(v2.normal);
    let raw_n = n0 * w0 + n1 * u + n2 * v;
    let shading_normal = if raw_n.length_squared() > 1e-8 {
        raw_n.normalize()
    } else {
        hit.hit.geom_normal
    };

    let uv = [
        v0.uv[0] * w0 + v1.uv[0] * u + v2.uv[0] * v,
        v0.uv[1] * w0 + v1.uv[1] * u + v2.uv[1] * v,
    ];

    let dp1 = p1 - p0;
    let dp2 = p2 - p0;
    let du1 = v1.uv[0] - v0.uv[0];
    let dv1 = v1.uv[1] - v0.uv[1];
    let du2 = v2.uv[0] - v0.uv[0];
    let dv2 = v2.uv[1] - v0.uv[1];
    let det = du1 * dv2 - du2 * dv1;
    let (tangent, bitangent) = if det.abs() > 1e-8 {
        let inv_det = 1.0 / det;
        let raw_t = (dp1 * dv2 - dp2 * dv1) * inv_det;
        let raw_b = (dp2 * du1 - dp1 * du2) * inv_det;
        let t_ortho = raw_t - shading_normal * raw_t.dot(shading_normal);
        if t_ortho.length_squared() > 1e-10 {
            let t = t_ortho.normalize();
            let cross_b = shading_normal.cross(t);
            let sign = if cross_b.dot(raw_b) < 0.0 { -1.0 } else { 1.0 };
            (t, cross_b * sign)
        } else {
            fallback_tangent_frame(shading_normal)
        }
    } else {
        fallback_tangent_frame(shading_normal)
    };

    Some(InterpolatedHit {
        world_pos,
        shading_normal,
        uv,
        tangent,
        bitangent,
    })
}

/// Two-level TLAS/BLAS accelerator over a compiled [`BuiltSceneMesh`].
#[derive(Clone, Debug, Default)]
pub struct SceneBvh {
    parts: Vec<ScenePartEntry>,
    mesh_to_entry: Vec<Option<usize>>,
    tlas: LinearBvh,
}

impl SceneBvh {
    /// Build a two-level SAH TLAS over per-part SAH BLAS trees for `mesh`.
    pub fn from_mesh(mesh: &BuiltSceneMesh) -> Self {
        let mut parts = Vec::with_capacity(mesh.parts.len());
        let mut mesh_to_entry = vec![None; mesh.parts.len()];
        let mut prim_bounds = Vec::with_capacity(mesh.parts.len());
        let mut prim_centroids = Vec::with_capacity(mesh.parts.len());

        for (part_index, part) in mesh.parts.iter().enumerate() {
            let Some(blas) = MeshBvh::from_part(part) else {
                continue;
            };
            let bounds = blas.bounds();
            let entry_idx = parts.len();
            mesh_to_entry[part_index] = Some(entry_idx);
            prim_bounds.push(bounds);
            prim_centroids.push(bounds.centroid());
            parts.push(ScenePartEntry {
                meta: ScenePartMeta {
                    part_index,
                    entity_id: part.entity_id.clone(),
                    entity_kind: part.entity_kind.clone(),
                    level_id: part.level_id.clone(),
                    sub_part: part.sub_part.clone(),
                    is_roof_or_ceiling: part.is_roof_or_ceiling,
                    is_wall: part.is_wall,
                    z_min_m: part.z_min_m,
                    z_max_m: part.z_max_m,
                    bounds,
                },
                blas,
            });
        }

        let tlas = LinearBvh::build(&prim_bounds, &prim_centroids);
        Self {
            parts,
            mesh_to_entry,
            tlas,
        }
    }

    /// Number of non-empty mesh parts indexed by the TLAS.
    pub fn part_count(&self) -> usize {
        self.parts.len()
    }

    /// Total valid triangles indexed across all part BLAS trees.
    pub fn triangle_count(&self) -> usize {
        self.parts.iter().map(|p| p.blas.triangle_count()).sum()
    }

    /// Enclosing world-space bounds in **meters**, or `None` when empty.
    pub fn bounds(&self) -> Option<Aabb> {
        self.tlas.bounds()
    }

    /// Look up part metadata by dense entry index (`0..self.part_count()`).
    pub fn part_meta(&self, entry_idx: usize) -> Option<&ScenePartMeta> {
        self.parts.get(entry_idx).map(|e| &e.meta)
    }

    /// Look up part metadata in `O(1)` by [`BuiltSceneMesh::parts`] index.
    pub fn part_meta_by_mesh_index(&self, part_index: usize) -> Option<&ScenePartMeta> {
        let entry_idx = (*self.mesh_to_entry.get(part_index)?)?;
        self.parts.get(entry_idx).map(|e| &e.meta)
    }

    /// Look up part BLAS in `O(1)` by [`BuiltSceneMesh::parts`] index.
    pub fn part_bvh_by_mesh_index(&self, part_index: usize) -> Option<&MeshBvh> {
        let entry_idx = (*self.mesh_to_entry.get(part_index)?)?;
        self.parts.get(entry_idx).map(|e| &e.blas)
    }

    /// Structural statistics for the Top-Level Acceleration Structure.
    pub fn tlas_stats(&self) -> BvhStats {
        self.tlas.stats()
    }

    /// Return `(total_blas_nodes, max_blas_depth)` aggregated across all part BLAS trees.
    pub fn aggregate_blas_stats(&self) -> (usize, usize) {
        let mut total_nodes = 0usize;
        let mut max_depth = 0usize;
        for entry in &self.parts {
            let s = entry.blas.stats();
            total_nodes += s.node_count;
            max_depth = max_depth.max(s.max_depth);
        }
        (total_nodes, max_depth)
    }

    /// Trace `ray` against all indexed parts and return the closest [`SceneHit`].
    pub fn intersect_ray(&self, ray: &Ray) -> Option<SceneHit> {
        self.intersect_ray_filtered(ray, |_| true)
    }

    /// Trace `ray` and return the closest [`SceneHit`] among parts accepted by `accept_part`.
    pub fn intersect_ray_filtered(
        &self,
        ray: &Ray,
        mut accept_part: impl FnMut(&ScenePartMeta) -> bool,
    ) -> Option<SceneHit> {
        let mut best_hit: Option<SceneHit> = None;
        self.tlas.traverse_closest(ray, |entry_idx, best_t| {
            let entry = &self.parts[entry_idx as usize];
            if !accept_part(&entry.meta) {
                return best_t;
            }
            let sub_ray = Ray::from_normalized(ray.origin, ray.dir, ray.t_min, best_t);
            if let Some(hit) = entry.blas.intersect_ray(&sub_ray) {
                if hit.t < best_t {
                    best_hit = Some(SceneHit {
                        part_index: entry.meta.part_index,
                        hit,
                    });
                    return hit.t;
                }
            }
            best_t
        });
        best_hit
    }

    /// Return `true` if `ray` hits any accepted part inside `[ray.t_min, ray.t_max]`.
    pub fn occluded_filtered(
        &self,
        ray: &Ray,
        mut accept_part: impl FnMut(&ScenePartMeta) -> bool,
    ) -> bool {
        self.tlas.traverse_any(ray, |entry_idx| {
            let entry = &self.parts[entry_idx as usize];
            accept_part(&entry.meta) && entry.blas.occluded(ray)
        })
    }

    /// Visit every triangle hit along `ray` in `[ray.t_min, ray.t_max]` on accepted parts.
    ///
    /// Stops early and returns `true` as soon as `on_hit` returns `true`. Returning `false`
    /// allows shadow-ray callers to accumulate transparent architectural glass attenuation
    /// across multiple panes without truncating `ray.t_max`.
    pub fn any_hit_filtered(
        &self,
        ray: &Ray,
        mut accept_part: impl FnMut(&ScenePartMeta) -> bool,
        mut on_hit: impl FnMut(SceneHit) -> bool,
    ) -> bool {
        self.tlas.traverse_any(ray, |entry_idx| {
            let entry = &self.parts[entry_idx as usize];
            if !accept_part(&entry.meta) {
                return false;
            }
            let part_index = entry.meta.part_index;
            entry
                .blas
                .any_hit(ray, |hit| on_hit(SceneHit { part_index, hit }))
        })
    }
}

/// Transformed mesh instance referencing a shared [`MeshBvh`] BLAS.
#[derive(Clone, Debug)]
pub struct BvhInstance {
    /// Index of the shared [`MeshBvh`] inside the caller's BLAS slice.
    pub blas_index: usize,
    /// Caller-supplied instance identifier.
    pub instance_id: u32,
    /// Local-to-world 4x4 transform matrix (meters, Z-up).
    pub world_from_local: Mat4,
    /// Precomputed inverse world-to-local matrix.
    pub local_from_world: Mat4,
    /// World-space AABB enclosing the transformed `local_bounds` in **meters**.
    pub world_bounds: Aabb,
}

impl BvhInstance {
    /// Construct an instance wrapper if `world_from_local` is invertible (`|det| > 1e-8`).
    pub fn new(
        blas_index: usize,
        instance_id: u32,
        world_from_local: Mat4,
        local_bounds: Aabb,
    ) -> Option<Self> {
        if world_from_local.determinant().abs() <= 1e-8 || !local_bounds.is_valid() {
            return None;
        }
        let local_from_world = world_from_local.inverse();
        let world_bounds = local_bounds.transform(world_from_local);
        Some(Self {
            blas_index,
            instance_id,
            world_from_local,
            local_from_world,
            world_bounds,
        })
    }
}

/// Closest ray intersection against an [`InstanceTlas`] in world **meters**.
#[derive(Copy, Clone, Debug, PartialEq)]
pub struct InstanceHit {
    /// Caller-supplied identifier of the hit [`BvhInstance`].
    pub instance_id: u32,
    /// Index of the referenced [`MeshBvh`].
    pub blas_index: usize,
    /// Triangle intersection converted into world-space distance and normal.
    pub hit: TriangleHit,
}

/// Instanced TLAS over shared [`MeshBvh`] BLAS assets with rigid/affine transforms.
#[derive(Clone, Debug, Default)]
pub struct InstanceTlas {
    instances: Vec<BvhInstance>,
    tlas: LinearBvh,
}

impl InstanceTlas {
    /// Build a SAH TLAS over `instances`.
    pub fn build(instances: Vec<BvhInstance>) -> Self {
        let mut prim_bounds = Vec::with_capacity(instances.len());
        let mut prim_centroids = Vec::with_capacity(instances.len());
        for inst in &instances {
            prim_bounds.push(inst.world_bounds);
            prim_centroids.push(inst.world_bounds.centroid());
        }
        let tlas = LinearBvh::build(&prim_bounds, &prim_centroids);
        Self { instances, tlas }
    }

    /// Number of instances in this TLAS.
    pub fn instance_count(&self) -> usize {
        self.instances.len()
    }

    /// Trace a world-space `ray` against `instances` and their shared `blases`.
    pub fn intersect_ray(&self, ray: &Ray, blases: &[MeshBvh]) -> Option<InstanceHit> {
        let mut best_hit: Option<InstanceHit> = None;
        self.tlas.traverse_closest(ray, |inst_idx, best_t| {
            let inst = &self.instances[inst_idx as usize];
            let Some(blas) = blases.get(inst.blas_index) else {
                return best_t;
            };
            let local_origin = inst.local_from_world.transform_point3(ray.origin);
            let local_dir_unnorm = inst.local_from_world.transform_vector3(ray.dir);
            let scale_len = local_dir_unnorm.length();
            if scale_len <= 1e-8 {
                return best_t;
            }
            let local_dir = local_dir_unnorm / scale_len;
            let local_ray = Ray::from_normalized(
                local_origin,
                local_dir,
                ray.t_min * scale_len,
                best_t * scale_len,
            );
            if let Some(mut local_hit) = blas.intersect_ray(&local_ray) {
                let world_t = local_hit.t / scale_len;
                if world_t >= ray.t_min && world_t < best_t {
                    let normal_matrix = inst.local_from_world.transpose();
                    let world_n = normal_matrix
                        .transform_vector3(local_hit.geom_normal)
                        .normalize_or_zero();
                    local_hit.t = world_t;
                    local_hit.geom_normal = world_n;
                    local_hit.front_face = world_n.dot(ray.dir) < 0.0;
                    best_hit = Some(InstanceHit {
                        instance_id: inst.instance_id,
                        blas_index: inst.blas_index,
                        hit: local_hit,
                    });
                    return world_t;
                }
            }
            best_t
        });
        best_hit
    }
}

/// Unaccelerated O(N) brute-force intersection against every triangle in `mesh` for verification.
pub fn brute_force_intersect_scene(mesh: &BuiltSceneMesh, ray: &Ray) -> Option<SceneHit> {
    let mut best_t = ray.t_max;
    let mut best_hit: Option<SceneHit> = None;
    for (part_index, part) in mesh.parts.iter().enumerate() {
        for (tri_idx, &[i0, i1, i2]) in part.triangles().iter().enumerate() {
            let (Some(a), Some(b), Some(c)) = (
                part.vertices.get(i0 as usize),
                part.vertices.get(i1 as usize),
                part.vertices.get(i2 as usize),
            ) else {
                continue;
            };
            let v0 = Vec3::from_array(a.pos);
            let v1 = Vec3::from_array(b.pos);
            let v2 = Vec3::from_array(c.pos);
            if !v0.is_finite() || !v1.is_finite() || !v2.is_finite() {
                continue;
            }
            if (v1 - v0).cross(v2 - v0).length_squared() <= 1e-12 {
                continue;
            }
            if let Some((t, u, v, geom_normal, front_face)) =
                intersect_triangle_two_sided(ray.origin, ray.dir, ray.t_min, best_t, v0, v1, v2)
            {
                if t < best_t {
                    best_t = t;
                    best_hit = Some(SceneHit {
                        part_index,
                        hit: TriangleHit {
                            t,
                            u,
                            v,
                            tri_index: tri_idx as u32,
                            geom_normal,
                            front_face,
                        },
                    });
                }
            }
        }
    }
    best_hit
}

/// Serializable build, traversal, and parity benchmark report for [`SceneBvh`].
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct BvhBenchmarkReport {
    /// Number of non-empty parts indexed by the TLAS.
    pub part_count: usize,
    /// Total triangles indexed across all part BLAS trees.
    pub triangle_count: usize,
    /// Total TLAS nodes.
    pub tlas_node_count: usize,
    /// Maximum TLAS tree depth.
    pub tlas_max_depth: usize,
    /// Sum of nodes across all part BLAS trees.
    pub blas_node_count: usize,
    /// Deepest part BLAS tree depth.
    pub blas_max_depth: usize,
    /// Wall-clock BVH build duration in **milliseconds**.
    pub build_ms: f64,
    /// Number of benchmark rays traced.
    pub ray_count: usize,
    /// Number of benchmark rays hitting scene geometry.
    pub hit_count: usize,
    /// Wall-clock BVH traversal duration in **milliseconds**.
    pub trace_ms: f64,
    /// Effective ray throughput in millions of rays per second (`Mrays/s`).
    pub mrays_per_sec: f64,
    /// Number of rays cross-checked against brute-force intersection.
    pub verified_rays: usize,
    /// Number of closest-hit distance mismatches beyond `1e-3` meters.
    pub brute_force_mismatches: usize,
}

#[inline]
fn splitmix64(state: &mut u64) -> u64 {
    *state = state.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = *state;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

#[inline]
fn rand_f32(state: &mut u64) -> f32 {
    let bits = splitmix64(state) >> 40;
    (bits as f32) / ((1u32 << 24) as f32)
}

fn generate_benchmark_rays(bounds: Aabb, count: usize) -> Vec<Ray> {
    let mut rng = 0x517C_C1B7_2722_0A95_u64;
    let center = bounds.centroid();
    let extent = bounds.extent().max(Vec3::splat(1.0));
    let radius = (extent.length() * 0.65).max(1.0);
    let mut rays = Vec::with_capacity(count);

    for i in 0..count {
        let ray = if i % 2 == 0 {
            // Exterior ray aimed into a random point inside the scene AABB.
            let theta = rand_f32(&mut rng) * std::f32::consts::TAU;
            let z_dir = rand_f32(&mut rng) * 2.0 - 1.0;
            let r_xy = (1.0 - z_dir * z_dir).max(0.0).sqrt();
            let offset = Vec3::new(r_xy * theta.cos(), r_xy * theta.sin(), z_dir) * (radius * 1.4);
            let origin = center + offset;
            let target = bounds.min
                + Vec3::new(
                    rand_f32(&mut rng) * extent.x,
                    rand_f32(&mut rng) * extent.y,
                    rand_f32(&mut rng) * extent.z,
                );
            Ray::new(origin, target - origin)
        } else {
            // Interior ray from inside the scene AABB in an isotropic direction.
            let origin = bounds.min
                + Vec3::new(
                    (0.1 + 0.8 * rand_f32(&mut rng)) * extent.x,
                    (0.1 + 0.8 * rand_f32(&mut rng)) * extent.y,
                    (0.1 + 0.8 * rand_f32(&mut rng)) * extent.z,
                );
            let theta = rand_f32(&mut rng) * std::f32::consts::TAU;
            let z_dir = rand_f32(&mut rng) * 2.0 - 1.0;
            let r_xy = (1.0 - z_dir * z_dir).max(0.0).sqrt();
            Ray::new(
                origin,
                Vec3::new(r_xy * theta.cos(), r_xy * theta.sin(), z_dir),
            )
        };
        if let Some(r) = ray {
            rays.push(r);
        }
    }
    rays
}

/// Build a [`SceneBvh`] for `mesh`, trace `ray_count` deterministic rays, and verify `verify_rays`
/// against brute-force intersection.
pub fn benchmark_scene_bvh(
    mesh: &BuiltSceneMesh,
    ray_count: usize,
    verify_rays: usize,
) -> BvhBenchmarkReport {
    let build_start = Instant::now();
    let bvh = SceneBvh::from_mesh(mesh);
    let build_ms = build_start.elapsed().as_secs_f64() * 1000.0;

    let bounds = bvh.bounds().unwrap_or(Aabb {
        min: Vec3::from_array(mesh.bounds_min),
        max: Vec3::from_array(mesh.bounds_max),
    });
    let rays = generate_benchmark_rays(bounds, ray_count);

    let trace_start = Instant::now();
    let mut hit_count = 0usize;
    for ray in &rays {
        if let Some(hit) = std::hint::black_box(bvh.intersect_ray(ray)) {
            std::hint::black_box(hit.hit.t);
            hit_count += 1;
        }
    }
    let trace_secs = trace_start.elapsed().as_secs_f64();
    let trace_ms = trace_secs * 1000.0;
    let mrays_per_sec = if trace_secs > 1e-9 {
        (rays.len() as f64 / trace_secs) / 1e6
    } else {
        0.0
    };

    let check_count = verify_rays.min(rays.len());
    let mut mismatches = 0usize;
    for ray in &rays[..check_count] {
        let bvh_hit = bvh.intersect_ray(ray);
        let ref_hit = brute_force_intersect_scene(mesh, ray);
        match (bvh_hit, ref_hit) {
            (Some(a), Some(b)) => {
                if (a.hit.t - b.hit.t).abs() > 1e-3 {
                    mismatches += 1;
                }
            }
            (None, None) => {}
            _ => mismatches += 1,
        }
    }

    let tlas_stats = bvh.tlas_stats();
    let (blas_node_count, blas_max_depth) = bvh.aggregate_blas_stats();

    BvhBenchmarkReport {
        part_count: bvh.part_count(),
        triangle_count: bvh.triangle_count(),
        tlas_node_count: tlas_stats.node_count,
        tlas_max_depth: tlas_stats.max_depth,
        blas_node_count,
        blas_max_depth,
        build_ms,
        ray_count: rays.len(),
        hit_count,
        trace_ms,
        mrays_per_sec,
        verified_rays: check_count,
        brute_force_mismatches: mismatches,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::Path;

    use crate::assets::load_glb_asset;
    use crate::materials::{glass_material, wall_finish_material};
    use crate::mesh::{MeshBuilder, PartFlags};

    fn brute_force_mesh(vertices: &[Vertex], indices: &[u32], ray: &Ray) -> Option<TriangleHit> {
        let mut best_t = ray.t_max;
        let mut best: Option<TriangleHit> = None;
        for (tri_idx, &[i0, i1, i2]) in indices.as_chunks::<3>().0.iter().enumerate() {
            let v0 = Vec3::from_array(vertices[i0 as usize].pos);
            let v1 = Vec3::from_array(vertices[i1 as usize].pos);
            let v2 = Vec3::from_array(vertices[i2 as usize].pos);
            if (v1 - v0).cross(v2 - v0).length_squared() <= 1e-12 {
                continue;
            }
            if let Some((t, u, v, geom_normal, front_face)) =
                intersect_triangle_two_sided(ray.origin, ray.dir, ray.t_min, best_t, v0, v1, v2)
            {
                if t < best_t {
                    best_t = t;
                    best = Some(TriangleHit {
                        t,
                        u,
                        v,
                        tri_index: tri_idx as u32,
                        geom_normal,
                        front_face,
                    });
                }
            }
        }
        best
    }

    #[test]
    fn bvh_node_is_32_bytes() {
        assert_eq!(std::mem::size_of::<BvhNode>(), 32);
    }

    #[test]
    fn aabb_ray_intersection_and_axis_aligned_rays() {
        let box_a = Aabb {
            min: Vec3::new(1.0, 2.0, 3.0),
            max: Vec3::new(3.0, 4.0, 5.0),
        };
        // Normal hit from outside
        let r_hit = Ray::new(Vec3::new(0.0, 3.0, 4.0), Vec3::X).unwrap();
        let entry = box_a
            .intersect_ray(r_hit.origin, r_hit.inv_dir, r_hit.t_min, r_hit.t_max)
            .expect("should hit box");
        assert!((entry - 1.0).abs() < 1e-5);

        // Axis-aligned ray lying right on the min slab edge (0.0 * inf trap check)
        let r_edge = Ray::new(Vec3::new(0.0, 2.0, 3.0), Vec3::X).unwrap();
        assert!(box_a
            .intersect_ray(r_edge.origin, r_edge.inv_dir, r_edge.t_min, r_edge.t_max)
            .is_some());

        // Axis-aligned miss outside Y slab
        let r_miss = Ray::new(Vec3::new(0.0, 1.5, 4.0), Vec3::X).unwrap();
        assert!(box_a
            .intersect_ray(r_miss.origin, r_miss.inv_dir, r_miss.t_min, r_miss.t_max)
            .is_none());

        // Origin inside box returns t_min
        let r_in = Ray::new(Vec3::new(2.0, 3.0, 4.0), Vec3::Z).unwrap();
        let in_entry = box_a
            .intersect_ray(r_in.origin, r_in.inv_dir, r_in.t_min, r_in.t_max)
            .expect("inside box should hit");
        assert!((in_entry - r_in.t_min).abs() < 1e-6);

        // Flat zero-thickness quad AABB
        let flat = Aabb {
            min: Vec3::new(0.0, 0.0, 2.0),
            max: Vec3::new(4.0, 4.0, 2.0),
        };
        let r_flat = Ray::new(Vec3::new(1.0, 1.0, 5.0), Vec3::NEG_Z).unwrap();
        let flat_entry = flat
            .intersect_ray(r_flat.origin, r_flat.inv_dir, r_flat.t_min, r_flat.t_max)
            .expect("flat AABB should intersect");
        assert!((flat_entry - 3.0).abs() < 1e-5);
    }

    #[test]
    fn triangle_intersection_barycentrics_and_winding() {
        let v0 = Vec3::new(0.0, 0.0, 0.0);
        let v1 = Vec3::new(2.0, 0.0, 0.0);
        let v2 = Vec3::new(0.0, 2.0, 0.0);

        // Front hit (from +Z looking down)
        let (t, u, v, n, front) = intersect_triangle_two_sided(
            Vec3::new(0.5, 0.5, 3.0),
            Vec3::NEG_Z,
            1e-4,
            100.0,
            v0,
            v1,
            v2,
        )
        .expect("should hit front face");
        assert!((t - 3.0).abs() < 1e-5);
        assert!((u - 0.25).abs() < 1e-5);
        assert!((v - 0.25).abs() < 1e-5);
        assert!((n - Vec3::Z).length() < 1e-5);
        assert!(front);

        // Back hit (from -Z looking up)
        let (tb, _, _, nb, back_front) = intersect_triangle_two_sided(
            Vec3::new(0.5, 0.5, -2.0),
            Vec3::Z,
            1e-4,
            100.0,
            v0,
            v1,
            v2,
        )
        .expect("should hit back face");
        assert!((tb - 2.0).abs() < 1e-5);
        assert!((nb - Vec3::Z).length() < 1e-5);
        assert!(!back_front);

        // Parallel ray misses
        assert!(intersect_triangle_two_sided(
            Vec3::new(0.5, 0.5, 1.0),
            Vec3::X,
            1e-4,
            100.0,
            v0,
            v1,
            v2
        )
        .is_none());

        // Respects t_max
        assert!(intersect_triangle_two_sided(
            Vec3::new(0.5, 0.5, 3.0),
            Vec3::NEG_Z,
            1e-4,
            2.5,
            v0,
            v1,
            v2
        )
        .is_none());
    }

    #[test]
    fn mesh_bvh_matches_brute_force() {
        let mut vertices = Vec::new();
        let mut indices = Vec::new();
        let mut rng = 0x1234_5678_9ABC_DEF0_u64;

        for tri_idx in 0..500u32 {
            let cx = (rand_f32(&mut rng) - 0.5) * 16.0;
            let cy = (rand_f32(&mut rng) - 0.5) * 16.0;
            let cz = rand_f32(&mut rng) * 6.0;
            let center = Vec3::new(cx, cy, cz);
            let a = center
                + Vec3::new(
                    rand_f32(&mut rng) - 0.5,
                    rand_f32(&mut rng) - 0.5,
                    rand_f32(&mut rng) - 0.5,
                );
            let b = center
                + Vec3::new(
                    rand_f32(&mut rng) - 0.5,
                    rand_f32(&mut rng) - 0.5,
                    rand_f32(&mut rng) - 0.5,
                );
            let c = center
                + Vec3::new(
                    rand_f32(&mut rng) - 0.5,
                    rand_f32(&mut rng) - 0.5,
                    rand_f32(&mut rng) - 0.5,
                );
            let n = (b - a).cross(c - a).normalize_or_zero().to_array();
            let base = vertices.len() as u32;
            vertices.push(Vertex {
                pos: a.to_array(),
                normal: n,
                uv: [0.0, 0.0],
            });
            vertices.push(Vertex {
                pos: b.to_array(),
                normal: n,
                uv: [1.0, 0.0],
            });
            vertices.push(Vertex {
                pos: c.to_array(),
                normal: n,
                uv: [0.0, 1.0],
            });
            indices.extend_from_slice(&[base, base + 1, base + 2]);
            let _ = tri_idx;
        }

        let bvh = MeshBvh::from_mesh(&vertices, &indices).expect("valid mesh");
        let rays = generate_benchmark_rays(bvh.bounds(), 2000);
        let mut hits = 0usize;
        for ray in &rays {
            let got = bvh.intersect_ray(ray);
            let expected = brute_force_mesh(&vertices, &indices, ray);
            match (got, expected) {
                (Some(g), Some(e)) => {
                    assert!((g.t - e.t).abs() < 1e-4);
                    assert_eq!(g.tri_index, e.tri_index);
                    hits += 1;
                }
                (None, None) => {}
                _ => panic!("mismatch between MeshBvh and brute force"),
            }
            assert_eq!(bvh.occluded(ray), expected.is_some());
        }
        assert!(hits > 100);
    }

    #[test]
    fn scene_bvh_filtered_and_any_hit() {
        let mut glass_mb = MeshBuilder::new();
        glass_mb.push_oriented_box(
            Vec3::new(0.0, 1.0, 1.0),
            0.0,
            Vec3::ZERO,
            Vec3::new(2.0, 0.04, 2.0),
        );
        let glass_part = glass_mb
            .into_part(
                "win_1",
                "opening",
                "lvl_0",
                "Glass",
                PartFlags::default(),
                glass_material(),
            )
            .unwrap();

        let mut wall_mb = MeshBuilder::new();
        wall_mb.push_oriented_box(
            Vec3::new(0.0, 3.0, 1.0),
            0.0,
            Vec3::ZERO,
            Vec3::new(2.0, 0.2, 2.0),
        );
        let wall_part = wall_mb
            .into_part(
                "wall_1",
                "wall",
                "lvl_0",
                "LeftFace",
                PartFlags {
                    is_roof_or_ceiling: false,
                    is_wall: true,
                },
                wall_finish_material("Drywall", None),
            )
            .unwrap();

        let mut scene_mesh = BuiltSceneMesh {
            parts: vec![glass_part, wall_part],
            ..BuiltSceneMesh::default()
        };
        scene_mesh.recompute_bounds();
        let bvh = SceneBvh::from_mesh(&scene_mesh);

        let ray = Ray::new(Vec3::new(0.0, -1.0, 1.0), Vec3::Y).unwrap();

        // Closest hit hits glass first
        let hit_glass = bvh.intersect_ray(&ray).expect("should hit glass");
        assert_eq!(hit_glass.part_index, 0);
        let interp = interpolate_scene_hit(&scene_mesh, &hit_glass).expect("interp");
        assert!((interp.world_pos.y - 0.98).abs() < 1e-3);

        // Filtered out glass hits wall behind it
        let hit_wall = bvh
            .intersect_ray_filtered(&ray, |meta| meta.entity_kind == "wall")
            .expect("should hit wall");
        assert_eq!(hit_wall.part_index, 1);

        // any_hit_filtered lets shadow rays pass through glass and stop on opaque wall
        let mut glass_hits = 0usize;
        let blocked = bvh.any_hit_filtered(
            &ray,
            |_| true,
            |hit| {
                let mat = scene_mesh.parts()[hit.part_index].material();
                if mat.is_architectural_glass() {
                    glass_hits += 1;
                    false
                } else {
                    true
                }
            },
        );
        assert!(blocked);
        assert!(glass_hits >= 1);
    }

    #[test]
    fn instance_tlas_rotated_scaled_instances() {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(Vec3::ZERO, 0.0, Vec3::new(0.0, 0.0, 0.5), Vec3::ONE);
        let part = mb
            .into_part(
                "box",
                "fixture",
                "lvl_0",
                "Body",
                PartFlags::default(),
                wall_finish_material("Drywall", None),
            )
            .unwrap();
        let blas = MeshBvh::from_part(&part).unwrap();
        let xf = Mat4::from_scale_rotation_translation(
            Vec3::new(2.0, 1.0, 0.5),
            glam::Quat::from_rotation_z(std::f32::consts::FRAC_PI_4),
            Vec3::new(3.0, -2.0, 1.0),
        );
        let inst = BvhInstance::new(0, 42, xf, blas.bounds()).expect("invertible");
        let tlas = InstanceTlas::build(vec![inst]);

        let ray = Ray::new(Vec3::new(3.0, -2.0, 5.0), Vec3::NEG_Z).unwrap();
        let hit = tlas
            .intersect_ray(&ray, &[blas])
            .expect("should hit scaled box");
        assert_eq!(hit.instance_id, 42);
        // Box top in local Z=1.0 -> scaled 0.5 + translated 1.0 = 1.5 -> t = 5.0 - 1.5 = 3.5
        assert!((hit.hit.t - 3.5).abs() < 1e-4);
        assert!((hit.hit.geom_normal - Vec3::Z).length() < 1e-4);
        assert!(hit.hit.front_face);
    }

    #[test]
    fn glb_asset_bvh_matches_brute_force() {
        let glb_path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../src/EstiSketch/assets_3d/furniture/sofa_3seat.glb");
        if !glb_path.is_file() {
            return;
        }
        let asset = load_glb_asset(&glb_path).expect("load sofa_3seat.glb");
        let bvhs = build_glb_asset_bvhs(&asset);
        assert!(!bvhs.is_empty());
        for (prim_idx, blas) in &bvhs {
            let prim = &asset.primitives[*prim_idx];
            let rays = generate_benchmark_rays(blas.bounds(), 200);
            for ray in &rays {
                let got = blas.intersect_ray(ray);
                let expected = brute_force_mesh(prim.vertices(), prim.indices(), ray);
                match (got, expected) {
                    (Some(g), Some(e)) => assert!((g.t - e.t).abs() < 1e-4),
                    (None, None) => {}
                    _ => panic!("GLB BVH mismatch on primitive {prim_idx}"),
                }
            }
        }
    }

    #[test]
    fn benchmark_scene_bvh_smoke() {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 1.2),
            0.2,
            Vec3::ZERO,
            Vec3::new(4.0, 3.0, 2.4),
        );
        let part = mb
            .into_part(
                "room_box",
                "room",
                "lvl_0",
                "Floor",
                PartFlags::default(),
                wall_finish_material("Drywall", None),
            )
            .unwrap();
        let mut scene_mesh = BuiltSceneMesh {
            parts: vec![part],
            ..BuiltSceneMesh::default()
        };
        scene_mesh.recompute_bounds();
        let report = benchmark_scene_bvh(&scene_mesh, 512, 64);
        assert_eq!(report.part_count, 1);
        assert!(report.triangle_count >= 12);
        assert_eq!(report.verified_rays, 64);
        assert_eq!(report.brute_force_mismatches, 0);
        assert!(report.hit_count > 0);
    }
}
