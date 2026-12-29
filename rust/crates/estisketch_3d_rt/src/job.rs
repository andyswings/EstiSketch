//! Progressive tile-based CPU render job with thread-safe framebuffer polling and cancellation.
//!
//! Designed for single-view foreground modal execution: renders 32×32 (or 64×64) tiles in
//! parallel across `rayon` worker threads while the UI polls progress and tone-mapped RGBA8
//! frames without blocking GTK 4 event dispatch.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::Instant;

use estisketch_3d_core::{BuiltSceneMesh, Camera3D, PickFilter};
use glam::Vec3;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};

use crate::camera::RtCamera;
use crate::integrator::{
    build_render_thread_pool, detected_cpu_threads, resolve_render_thread_count,
    trace_path_with_aov, RenderConfig, RtScene,
};
use crate::rng::Rng;
use crate::sky::PreethamSky;
use crate::textures::TextureLibrary;
use crate::tonemap::{encode_rgba8, encode_rgba8_post, PostProcessSettings, ToneMapper};

/// Thread-safe progress snapshot returned by [`RenderJob::poll`].
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct RenderProgress {
    /// Target image width in **pixels**.
    pub width: u32,
    /// Target image height in **pixels**.
    pub height: u32,
    /// Completed full-frame sample passes (`0..=target_samples`).
    pub completed_samples: u32,
    /// Requested target samples per pixel.
    pub target_samples: u32,
    /// Total completed tile-pass units across the progressive schedule.
    pub completed_tiles: usize,
    /// Total scheduled tile-pass units (`tiles_per_pass * total_passes`).
    pub total_tiles: usize,
    /// Current progressive pass index (`0..=total_passes`).
    pub pass_index: u32,
    /// Total number of progressive refinement passes.
    pub total_passes: u32,
    /// Elapsed wall-clock render duration in **milliseconds**.
    pub elapsed_ms: f64,
    /// True once the worker thread has finished (completed, cancelled, or errored).
    pub is_done: bool,
    /// True if interrupted early by cancellation.
    pub cancelled: bool,
    /// True when new pixel samples have been written since the last [`RenderJob::copy_tonemapped_rgba`].
    pub dirty: bool,
    /// Effective worker thread count allocated for this render job.
    #[serde(default)]
    pub effective_threads: usize,
    /// Optional fatal error message if rendering failed.
    pub error: Option<String>,
}

struct SharedRenderState {
    accum_hdr: Vec<[f32; 3]>,
    accum_albedo: Vec<[f32; 3]>,
    accum_normal: Vec<[f32; 3]>,
    sample_counts: Vec<u32>,
    completed_samples: u32,
    completed_tiles: usize,
    pass_index: u32,
    is_done: bool,
    cancelled: bool,
    dirty: bool,
    error: Option<String>,
    elapsed_ms: f64,
}

fn lock_unpoisoned(mutex: &Mutex<SharedRenderState>) -> MutexGuard<'_, SharedRenderState> {
    match mutex.lock() {
        Ok(guard) => guard,
        Err(poisoned) => poisoned.into_inner(),
    }
}

/// Partition `target_samples` into progressive refinement batches `(start_sample, batch_count)`
/// starting at `[1, 1, 2, 4, ...]` and capped at `8` samples per pass.
pub fn build_pass_schedule(target_samples: u32) -> Vec<(u32, u32)> {
    let mut schedule = Vec::new();
    let mut done = 0u32;
    let mut next_batch = 1u32;
    while done < target_samples {
        let count = next_batch.min(target_samples - done);
        schedule.push((done, count));
        done += count;
        if schedule.len() >= 2 {
            next_batch = (next_batch * 2).min(8);
        }
    }
    schedule
}

/// Progressive foreground CPU path-tracing job backed by `rayon` tile parallelism.
pub struct RenderJob {
    width: u32,
    height: u32,
    target_samples: u32,
    total_tiles: usize,
    total_passes: u32,
    effective_threads: usize,
    default_exposure_ev: f32,
    default_tone_mapper: ToneMapper,
    started_at: Instant,
    cancel: Arc<AtomicBool>,
    shared: Arc<Mutex<SharedRenderState>>,
    worker: Option<JoinHandle<()>>,
}

enum RtSceneSource {
    Compiled(Box<RtScene>),
    Parts {
        mesh: BuiltSceneMesh,
        textures: TextureLibrary,
        filter: PickFilter,
    },
}

impl RenderJob {
    /// Validate `config`/`camera` and launch a progressive tiled render on a background worker
    /// thread using `rayon` across CPU cores.
    pub fn start(scene: RtScene, camera: Camera3D, config: RenderConfig) -> Result<Self, String> {
        Self::start_internal(RtSceneSource::Compiled(Box::new(scene)), camera, config)
    }

    /// Validate `config`/`camera` and build the [`RtScene`] (including SAH BVH) inside the
    /// spawned background worker thread so UI callers never stall on scene compilation.
    pub fn start_from_parts(
        mesh: BuiltSceneMesh,
        textures: TextureLibrary,
        filter: PickFilter,
        camera: Camera3D,
        config: RenderConfig,
    ) -> Result<Self, String> {
        Self::start_internal(
            RtSceneSource::Parts {
                mesh,
                textures,
                filter,
            },
            camera,
            config,
        )
    }

    fn start_internal(
        scene_source: RtSceneSource,
        camera: Camera3D,
        config: RenderConfig,
    ) -> Result<Self, String> {
        if config.width == 0 || config.height == 0 {
            return Err(format!(
                "Render dimensions must be positive (got {}x{})",
                config.width, config.height
            ));
        }
        if config.samples == 0 {
            return Err("Render sample count must be at least 1".to_string());
        }
        if config.tile_size == 0 {
            return Err("Render tile_size must be at least 1".to_string());
        }
        let pixel_count = (config.width as usize)
            .checked_mul(config.height as usize)
            .ok_or_else(|| "Render resolution overflows pixel count".to_string())?;

        let rt_cam = RtCamera::new(&camera, config.width, config.height)?;
        let effective_threads =
            resolve_render_thread_count(config.max_threads, detected_cpu_threads());
        let pool = build_render_thread_pool(effective_threads)?;
        let schedule = build_pass_schedule(config.samples);
        let tiles = build_tile_rects(config.width, config.height, config.tile_size);
        let total_passes = schedule.len() as u32;
        let total_tiles = tiles.len().saturating_mul(schedule.len());

        let started_at = Instant::now();
        let cancel = Arc::new(AtomicBool::new(false));
        let shared = Arc::new(Mutex::new(SharedRenderState {
            accum_hdr: vec![[0.0f32; 3]; pixel_count],
            accum_albedo: vec![[0.0f32; 3]; pixel_count],
            accum_normal: vec![[0.0f32; 3]; pixel_count],
            sample_counts: vec![0u32; pixel_count],
            completed_samples: 0,
            completed_tiles: 0,
            pass_index: 0,
            is_done: false,
            cancelled: false,
            dirty: false,
            error: None,
            elapsed_ms: 0.0,
        }));

        let worker_cancel = Arc::clone(&cancel);
        let worker_shared = Arc::clone(&shared);
        let width = config.width;
        let height = config.height;
        let target_samples = config.samples;
        let default_exposure_ev = config.exposure_ev;
        let default_tone_mapper = config.tone_mapper;

        let handle = std::thread::Builder::new()
            .name("estisketch-rt-job".to_string())
            .spawn(move || {
                let scene = match scene_source {
                    RtSceneSource::Compiled(compiled) => *compiled,
                    RtSceneSource::Parts {
                        mesh,
                        textures,
                        filter,
                    } => {
                        if worker_cancel.load(Ordering::Relaxed) {
                            let mut st = lock_unpoisoned(&worker_shared);
                            st.is_done = true;
                            st.cancelled = true;
                            st.elapsed_ms = started_at.elapsed().as_secs_f64() * 1000.0;
                            st.dirty = true;
                            return;
                        }
                        RtScene::new(mesh, textures, filter)
                    }
                };
                if worker_cancel.load(Ordering::Relaxed) {
                    let mut st = lock_unpoisoned(&worker_shared);
                    st.is_done = true;
                    st.cancelled = true;
                    st.elapsed_ms = started_at.elapsed().as_secs_f64() * 1000.0;
                    st.dirty = true;
                    return;
                }
                let sky = PreethamSky::new(&config.sky);
                pool.install(|| {
                    for (start_sample, batch_count) in schedule {
                        if worker_cancel.load(Ordering::Relaxed) {
                            break;
                        }
                        tiles.par_iter().for_each(|&(tx, ty, tw, th)| {
                            if worker_cancel.load(Ordering::Relaxed) {
                                return;
                            }
                            let tile_len = (tw as usize) * (th as usize);
                            let mut tile_sums = vec![[0.0f32; 3]; tile_len];
                            let mut tile_albedo = vec![[0.0f32; 3]; tile_len];
                            let mut tile_normal = vec![[0.0f32; 3]; tile_len];
                            for dy in 0..th {
                                if worker_cancel.load(Ordering::Relaxed) {
                                    return;
                                }
                                let py = ty + dy;
                                for dx in 0..tw {
                                    let px = tx + dx;
                                    let mut sum = Vec3::ZERO;
                                    let mut sum_alb = Vec3::ZERO;
                                    let mut sum_nrm = Vec3::ZERO;
                                    for s in 0..batch_count {
                                        let sample_idx = start_sample + s;
                                        let mut rng =
                                            Rng::for_pixel(px, py, sample_idx, config.seed);
                                        let (ju, jv) = if config.samples == 1 {
                                            (0.5, 0.5)
                                        } else {
                                            (rng.next_f32(), rng.next_f32())
                                        };
                                        let ray = rt_cam.generate_ray(px, py, ju, jv);
                                        let sample = trace_path_with_aov(
                                            &scene, &sky, &config, &ray, &mut rng,
                                        );
                                        sum += sample.radiance;
                                        sum_alb += sample.albedo;
                                        sum_nrm += sample.normal;
                                    }
                                    let idx = (dy as usize) * (tw as usize) + (dx as usize);
                                    tile_sums[idx] = sum.to_array();
                                    tile_albedo[idx] = sum_alb.to_array();
                                    tile_normal[idx] = sum_nrm.to_array();
                                }
                            }

                            if worker_cancel.load(Ordering::Relaxed) {
                                return;
                            }
                            let mut st = lock_unpoisoned(&worker_shared);
                            for dy in 0..th {
                                let src_row = (dy as usize) * (tw as usize);
                                let dst_row =
                                    ((ty + dy) as usize) * (width as usize) + (tx as usize);
                                for dx in 0..(tw as usize) {
                                    let dst = dst_row + dx;
                                    let src_i = src_row + dx;
                                    let src = tile_sums[src_i];
                                    let src_a = tile_albedo[src_i];
                                    let src_n = tile_normal[src_i];
                                    st.accum_hdr[dst][0] += src[0];
                                    st.accum_hdr[dst][1] += src[1];
                                    st.accum_hdr[dst][2] += src[2];
                                    st.accum_albedo[dst][0] += src_a[0];
                                    st.accum_albedo[dst][1] += src_a[1];
                                    st.accum_albedo[dst][2] += src_a[2];
                                    st.accum_normal[dst][0] += src_n[0];
                                    st.accum_normal[dst][1] += src_n[1];
                                    st.accum_normal[dst][2] += src_n[2];
                                    st.sample_counts[dst] += batch_count;
                                }
                            }
                            st.completed_tiles += 1;
                            st.dirty = true;
                        });

                        if worker_cancel.load(Ordering::Relaxed) {
                            break;
                        }
                        let mut st = lock_unpoisoned(&worker_shared);
                        st.completed_samples = start_sample + batch_count;
                        st.pass_index += 1;
                        st.dirty = true;
                    }
                });

                let mut st = lock_unpoisoned(&worker_shared);
                st.is_done = true;
                st.cancelled = worker_cancel.load(Ordering::Relaxed);
                st.elapsed_ms = started_at.elapsed().as_secs_f64() * 1000.0;
                st.dirty = true;
            })
            .map_err(|e| format!("Failed to spawn ray-trace worker thread: {e}"))?;

        Ok(Self {
            width,
            height,
            target_samples,
            total_tiles,
            total_passes,
            effective_threads,
            default_exposure_ev,
            default_tone_mapper,
            started_at,
            cancel,
            shared,
            worker: Some(handle),
        })
    }

    /// Image width in **pixels**.
    pub fn width(&self) -> u32 {
        self.width
    }

    /// Image height in **pixels**.
    pub fn height(&self) -> u32 {
        self.height
    }

    /// Default exposure compensation (`EV`) configured when starting this job.
    pub fn default_exposure_ev(&self) -> f32 {
        self.default_exposure_ev
    }

    /// Default [`ToneMapper`] configured when starting this job.
    pub fn default_tone_mapper(&self) -> ToneMapper {
        self.default_tone_mapper
    }

    /// Effective worker thread count allocated for this render job.
    pub fn effective_threads(&self) -> usize {
        self.effective_threads
    }

    /// Poll current tile/sample progress and elapsed time without blocking workers.
    pub fn poll(&self) -> RenderProgress {
        let st = lock_unpoisoned(&self.shared);
        let elapsed_ms = if st.is_done {
            st.elapsed_ms
        } else {
            self.started_at.elapsed().as_secs_f64() * 1000.0
        };
        RenderProgress {
            width: self.width,
            height: self.height,
            completed_samples: st.completed_samples,
            target_samples: self.target_samples,
            completed_tiles: st.completed_tiles,
            total_tiles: self.total_tiles,
            pass_index: st.pass_index,
            total_passes: self.total_passes,
            elapsed_ms,
            is_done: st.is_done,
            cancelled: st.cancelled,
            dirty: st.dirty,
            effective_threads: self.effective_threads,
            error: st.error.clone(),
        }
    }

    /// Snapshot, normalize, and tone-map the current HDR accumulation buffer into sRGB RGBA8.
    ///
    /// Clears the `dirty` flag atomically while copying the HDR sums so exposure or tone-mapper
    /// adjustments can be re-applied instantaneously without re-tracing any rays.
    pub fn copy_tonemapped_rgba(&self, exposure_ev: f32, tone_mapper: ToneMapper) -> Vec<u8> {
        let normalized: Vec<[f32; 3]> = {
            let mut st = lock_unpoisoned(&self.shared);
            st.dirty = false;
            st.accum_hdr
                .iter()
                .zip(st.sample_counts.iter())
                .map(|(&sum, &cnt)| {
                    if cnt == 0 {
                        [0.0, 0.0, 0.0]
                    } else {
                        let inv = 1.0 / (cnt as f32);
                        [sum[0] * inv, sum[1] * inv, sum[2] * inv]
                    }
                })
                .collect()
        };
        encode_rgba8(&normalized, tone_mapper, exposure_ev)
    }

    /// Snapshot, normalize, and encode HDR buffer with live bloom, warmth, and contrast grading.
    pub fn copy_tonemapped_rgba_post(&self, post: &PostProcessSettings) -> Vec<u8> {
        let (width, height, normalized) = {
            let mut st = lock_unpoisoned(&self.shared);
            st.dirty = false;
            let norm: Vec<[f32; 3]> = st
                .accum_hdr
                .iter()
                .zip(st.sample_counts.iter())
                .map(|(&sum, &cnt)| {
                    if cnt == 0 {
                        [0.0, 0.0, 0.0]
                    } else {
                        let inv = 1.0 / (cnt as f32);
                        [sum[0] * inv, sum[1] * inv, sum[2] * inv]
                    }
                })
                .collect();
            (self.width as usize, self.height as usize, norm)
        };
        encode_rgba8_post(&normalized, width, height, post)
    }

    /// Snapshot normalized linear HDR RGB, first-hit Albedo AOV, and unit World Normal AOV
    /// buffers packed as little-endian `f32` triplets (`width * height * 12` bytes each).
    pub fn copy_hdr_and_aov_f32_bytes(&self, clear_dirty: bool) -> (Vec<u8>, Vec<u8>, Vec<u8>) {
        let mut st = lock_unpoisoned(&self.shared);
        if clear_dirty {
            st.dirty = false;
        }
        let pixel_count = st.sample_counts.len();
        let byte_len = pixel_count * 12;
        let mut hdr_bytes = vec![0u8; byte_len];
        let mut alb_bytes = vec![0u8; byte_len];
        let mut nrm_bytes = vec![0u8; byte_len];
        let write_triplet = |dst: &mut [u8], vals: [f32; 3]| {
            dst[0..4].copy_from_slice(&vals[0].to_le_bytes());
            dst[4..8].copy_from_slice(&vals[1].to_le_bytes());
            dst[8..12].copy_from_slice(&vals[2].to_le_bytes());
        };
        for i in 0..pixel_count {
            let cnt = st.sample_counts[i];
            if cnt == 0 {
                continue;
            }
            let off = i * 12;
            let inv = 1.0 / (cnt as f32);
            let h = st.accum_hdr[i];
            let a = st.accum_albedo[i];
            let n_raw = Vec3::from_array(st.accum_normal[i]) * inv;
            let n = if n_raw.length_squared() > 1e-6 {
                n_raw.normalize()
            } else {
                Vec3::ZERO
            };
            let clean_hdr = |v: f32| if v.is_finite() { v.max(0.0) } else { 0.0 };
            let clean_alb = |v: f32| {
                if v.is_finite() {
                    v.clamp(0.0, 1.0)
                } else {
                    0.0
                }
            };
            let clean_nrm = |v: f32| if v.is_finite() { v } else { 0.0 };
            write_triplet(
                &mut hdr_bytes[off..off + 12],
                [
                    clean_hdr(h[0] * inv),
                    clean_hdr(h[1] * inv),
                    clean_hdr(h[2] * inv),
                ],
            );
            write_triplet(
                &mut alb_bytes[off..off + 12],
                [
                    clean_alb(a[0] * inv),
                    clean_alb(a[1] * inv),
                    clean_alb(a[2] * inv),
                ],
            );
            write_triplet(
                &mut nrm_bytes[off..off + 12],
                [clean_nrm(n.x), clean_nrm(n.y), clean_nrm(n.z)],
            );
        }
        (hdr_bytes, alb_bytes, nrm_bytes)
    }

    /// Request cooperative cancellation between tiles and scanlines.
    pub fn cancel(&self) {
        self.cancel.store(true, Ordering::Relaxed);
    }

    /// Detach the underlying worker thread [`JoinHandle`] if still running (for GIL-free waiting).
    pub fn take_worker(&mut self) -> Option<JoinHandle<()>> {
        self.worker.take()
    }

    /// Block until the worker thread exits and return the final [`RenderProgress`].
    pub fn wait(&mut self) -> RenderProgress {
        if let Some(handle) = self.worker.take() {
            let _ = handle.join();
        }
        self.poll()
    }
}

impl Drop for RenderJob {
    fn drop(&mut self) {
        self.cancel();
        if let Some(handle) = self.worker.take() {
            let _ = handle.join();
        }
    }
}

fn build_tile_rects(width: u32, height: u32, tile_size: u32) -> Vec<(u32, u32, u32, u32)> {
    let mut tiles = Vec::new();
    let mut ty = 0u32;
    while ty < height {
        let th = tile_size.min(height - ty);
        let mut tx = 0u32;
        while tx < width {
            let tw = tile_size.min(width - tx);
            tiles.push((tx, ty, tw, th));
            tx += tile_size;
        }
        ty += tile_size;
    }
    tiles
}

#[cfg(test)]
mod tests {
    use super::*;
    use estisketch_3d_core::materials::wall_finish_material;
    use estisketch_3d_core::{BuiltSceneMesh, MeshBuilder, PartFlags, PickFilter};

    use crate::integrator::render_image;
    use crate::sky::{SkyConfig, SunConfig};
    use crate::textures::TextureLibrary;

    fn sample_rt_scene() -> RtScene {
        let mut mb = MeshBuilder::new();
        mb.push_oriented_box(
            Vec3::new(0.0, 0.0, 0.5),
            0.2,
            Vec3::ZERO,
            Vec3::new(3.0, 2.0, 1.0),
        );
        let part = mb
            .into_part(
                "room_1",
                "room",
                "lvl_0",
                "Floor",
                PartFlags::default(),
                wall_finish_material("Brick", None),
            )
            .unwrap();
        let mut mesh = BuiltSceneMesh {
            parts: vec![part],
            ..BuiltSceneMesh::default()
        };
        mesh.recompute_bounds();
        RtScene::new(mesh, TextureLibrary::new(), PickFilter::default())
    }

    #[test]
    fn build_pass_schedule_sums_to_target() {
        for target in [1, 2, 3, 4, 8, 16, 32, 128] {
            let sched = build_pass_schedule(target);
            let total: u32 = sched.iter().map(|&(_, c)| c).sum();
            assert_eq!(total, target);
            assert_eq!(sched[0], (0, 1));
        }
    }

    #[test]
    fn render_job_completes_and_matches_sync_render() {
        let scene_sync = sample_rt_scene();
        let scene_job = sample_rt_scene();
        let mut cam = Camera3D::default();
        cam.fit_bounds([-2.0, -2.0, 0.0], [2.0, 2.0, 1.5]);

        let cfg = RenderConfig {
            width: 48,
            height: 36,
            samples: 8,
            tile_size: 16,
            seed: 42,
            sky: SkyConfig {
                sun: SunConfig::Angles {
                    north_angle_deg: 0.0,
                    azimuth_deg: 145.0,
                    elevation_deg: 48.0,
                },
                ..SkyConfig::default()
            },
            ..RenderConfig::default()
        };

        let sync_out = render_image(&scene_sync, &cam, &cfg).unwrap();
        let mut job = RenderJob::start(scene_job, cam, cfg.clone()).unwrap();
        let done = job.wait();
        assert!(done.is_done);
        assert!(!done.cancelled);
        assert_eq!(done.completed_samples, 8);
        assert_eq!(done.completed_tiles, done.total_tiles);
        assert!(done.error.is_none());

        let job_rgba = job.copy_tonemapped_rgba(cfg.exposure_ev, cfg.tone_mapper);
        assert_eq!(job_rgba, sync_out.rgba8);
        assert!(!job.poll().dirty);

        // Instant re-exposure and tone-map switch without re-rendering
        let boosted = job.copy_tonemapped_rgba(2.0, ToneMapper::AcesFilmic);
        let agx_out = job.copy_tonemapped_rgba(0.0, ToneMapper::AgX);
        assert_ne!(boosted, job_rgba);
        assert_ne!(agx_out, job_rgba);
    }

    #[test]
    fn render_job_cancels_cleanly_and_rejects_invalid_config() {
        let scene = sample_rt_scene();
        let cam = Camera3D::default();
        assert!(RenderJob::start(
            sample_rt_scene(),
            cam.clone(),
            RenderConfig {
                width: 0,
                ..RenderConfig::default()
            },
        )
        .is_err());

        let cfg = RenderConfig {
            width: 128,
            height: 128,
            samples: 64,
            tile_size: 16,
            ..RenderConfig::default()
        };
        let mut job = RenderJob::start(scene, cam, cfg).unwrap();
        job.cancel();
        let done = job.wait();
        assert!(done.is_done);
        assert!(done.cancelled || done.completed_samples == 64);
    }

    #[test]
    fn render_job_respects_thread_cap_and_matches_auto() {
        let mut cam = Camera3D::default();
        cam.fit_bounds([-2.0, -2.0, 0.0], [2.0, 2.0, 1.5]);

        let cfg_auto = RenderConfig {
            width: 32,
            height: 24,
            samples: 4,
            tile_size: 16,
            seed: 9,
            max_threads: None,
            ..RenderConfig::default()
        };
        let cfg_single = RenderConfig {
            max_threads: Some(1),
            ..cfg_auto.clone()
        };

        let expected_auto = resolve_render_thread_count(None, detected_cpu_threads());
        let mut job_auto = RenderJob::start(sample_rt_scene(), cam.clone(), cfg_auto).unwrap();
        let mut job_single = RenderJob::start(sample_rt_scene(), cam, cfg_single).unwrap();

        assert_eq!(job_auto.effective_threads(), expected_auto);
        assert_eq!(job_single.effective_threads(), 1);
        assert_eq!(job_single.poll().effective_threads, 1);

        let done_auto = job_auto.wait();
        let done_single = job_single.wait();
        assert_eq!(done_auto.effective_threads, expected_auto);
        assert_eq!(done_single.effective_threads, 1);

        let rgba_auto = job_auto.copy_tonemapped_rgba(0.0, ToneMapper::AcesFilmic);
        let rgba_single = job_single.copy_tonemapped_rgba(0.0, ToneMapper::AcesFilmic);
        assert_eq!(rgba_auto, rgba_single);
    }
}
