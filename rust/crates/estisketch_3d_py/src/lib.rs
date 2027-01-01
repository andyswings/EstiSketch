use std::collections::HashMap;
use std::path::Path;

use estisketch_3d_core::{
    build_scene_mesh_with_assets, convert_3d_asset_to_glb, convert_3d_asset_to_glb_with_options,
    inspect_3d_asset_file, inspect_3d_asset_with_options as inspect_3d_asset_with_options_core,
    write_glb_file, write_glb_file_with_textures, write_obj_file, AssetImportOptions, AssetLibrary,
    BuiltSceneMesh, Camera3D, CameraState, EncodedImage, PickFilter, SceneDeltaIR, SceneIR,
    ScenePicker, SceneState, SectionPlane, SCENE_IR_SCHEMA_VERSION,
};
use estisketch_3d_gl::{CameraMode, CameraPreset, GlRenderer, RenderQuality, RenderStyle};
use estisketch_3d_rt::{
    default_gentle_thread_count, detected_cpu_threads, render_image as rt_render_image,
    PostProcessSettings, RenderConfig, RenderJob, RtScene, SkyConfig, SunConfig, TextureLibrary,
    ToneMapper,
};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

fn to_py_value_error(err: impl std::fmt::Display) -> PyErr {
    PyValueError::new_err(err.to_string())
}

fn to_py_runtime_error(err: impl std::fmt::Display) -> PyErr {
    PyRuntimeError::new_err(err.to_string())
}

#[pyfunction]
fn rt_thread_info() -> (usize, usize) {
    let avail = detected_cpu_threads();
    (default_gentle_thread_count(avail), avail)
}

#[pyfunction]
fn echo_scene_ir(scene_json: &str) -> PyResult<String> {
    let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
    if scene.schema_version != SCENE_IR_SCHEMA_VERSION {
        return Err(PyValueError::new_err(format!(
            "Unsupported SceneIR schema_version {} (expected {})",
            scene.schema_version, SCENE_IR_SCHEMA_VERSION
        )));
    }
    serde_json::to_string(&scene).map_err(to_py_value_error)
}

#[pyfunction]
fn summarize_scene_ir(scene_json: &str) -> PyResult<String> {
    let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
    let mut state = SceneState::new();
    let summary = state.load_scene(scene).map_err(to_py_value_error)?;
    serde_json::to_string(&summary).map_err(to_py_value_error)
}

#[pyfunction]
fn scene_mesh_stats(scene_json: &str) -> PyResult<String> {
    let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
    let mut state = SceneState::new();
    state.load_scene(scene).map_err(to_py_value_error)?;
    let built = build_scene_mesh_with_assets(&state, None);
    serde_json::to_string(&built.stats()).map_err(to_py_runtime_error)
}

#[pyfunction]
fn export_scene_glb(scene_json: &str, output_path: &str) -> PyResult<usize> {
    let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
    let mut state = SceneState::new();
    state.load_scene(scene).map_err(to_py_value_error)?;
    let built = build_scene_mesh_with_assets(&state, None);
    write_glb_file(Path::new(output_path), &built, &state.sun).map_err(to_py_runtime_error)
}

#[pyfunction]
#[pyo3(signature = (scene_json, output_path, asset_root = None))]
fn export_scene_obj(
    scene_json: &str,
    output_path: &str,
    asset_root: Option<&str>,
) -> PyResult<usize> {
    let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
    let mut state = SceneState::new();
    state.load_scene(scene).map_err(to_py_value_error)?;
    let mut assets = match asset_root {
        Some(root) if !root.trim().is_empty() => {
            Some(AssetLibrary::load_from_dir(Path::new(root)).map_err(to_py_runtime_error)?)
        }
        _ => None,
    };
    let built = build_scene_mesh_with_assets(&state, assets.as_mut());
    write_obj_file(Path::new(output_path), &built).map_err(to_py_runtime_error)
}

#[pyfunction]
#[pyo3(signature = (scene_json, asset_root = None, ray_count = 4096, verify_rays = 64))]
fn benchmark_scene_bvh(
    scene_json: &str,
    asset_root: Option<&str>,
    ray_count: usize,
    verify_rays: usize,
) -> PyResult<String> {
    let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
    let mut state = SceneState::new();
    state.load_scene(scene).map_err(to_py_value_error)?;
    let mut assets = match asset_root {
        Some(root) if !root.trim().is_empty() => {
            Some(AssetLibrary::load_from_dir(Path::new(root)).map_err(to_py_runtime_error)?)
        }
        _ => None,
    };
    let built = build_scene_mesh_with_assets(&state, assets.as_mut());
    let report = estisketch_3d_core::benchmark_scene_bvh(&built, ray_count, verify_rays);
    serde_json::to_string(&report).map_err(to_py_runtime_error)
}

#[pyfunction]
fn inspect_3d_asset(path: &str) -> PyResult<String> {
    let info = inspect_3d_asset_file(Path::new(path)).map_err(to_py_runtime_error)?;
    serde_json::to_string(&info).map_err(to_py_runtime_error)
}

#[pyfunction]
fn import_3d_asset_to_glb(input_path: &str, output_glb_path: &str) -> PyResult<String> {
    let info = convert_3d_asset_to_glb(Path::new(input_path), Path::new(output_glb_path))
        .map_err(to_py_runtime_error)?;
    serde_json::to_string(&info).map_err(to_py_runtime_error)
}

#[pyfunction]
fn inspect_3d_asset_with_options(path: &str, options_json: &str) -> PyResult<String> {
    let opts: AssetImportOptions = if options_json.trim().is_empty() {
        AssetImportOptions::default()
    } else {
        serde_json::from_str(options_json).map_err(to_py_value_error)?
    };
    let info =
        inspect_3d_asset_with_options_core(Path::new(path), &opts).map_err(to_py_runtime_error)?;
    serde_json::to_string(&info).map_err(to_py_runtime_error)
}

#[pyfunction]
fn import_3d_asset_with_options(
    input_path: &str,
    output_glb_path: &str,
    options_json: &str,
) -> PyResult<String> {
    let opts: AssetImportOptions = if options_json.trim().is_empty() {
        AssetImportOptions::default()
    } else {
        serde_json::from_str(options_json).map_err(to_py_value_error)?
    };
    let info = convert_3d_asset_to_glb_with_options(
        Path::new(input_path),
        Path::new(output_glb_path),
        &opts,
    )
    .map_err(to_py_runtime_error)?;
    serde_json::to_string(&info).map_err(to_py_runtime_error)
}

#[pyclass]
pub struct NativeSceneSession {
    state: SceneState,
    renderer: GlRenderer,
    assets: Option<AssetLibrary>,
    encoded_textures: HashMap<String, EncodedImage>,
    cached_mesh: Option<BuiltSceneMesh>,
    cached_picker: Option<ScenePicker>,
    has_loaded_once: bool,
}

impl NativeSceneSession {
    fn rebuild_mesh(&mut self) -> BuiltSceneMesh {
        build_scene_mesh_with_assets(&self.state, self.assets.as_mut())
    }

    fn ensure_mesh(&mut self, auto_fit: bool) -> &BuiltSceneMesh {
        if self.cached_mesh.is_none() {
            let built = self.rebuild_mesh();
            self.renderer
                .set_scene_mesh(built.clone(), self.state.sun.clone(), auto_fit);
            self.cached_mesh = Some(built);
            self.cached_picker = None;
        }
        self.cached_mesh
            .get_or_insert_with(|| build_scene_mesh_with_assets(&self.state, None))
    }

    fn ensure_picker(&mut self) -> &ScenePicker {
        if self.cached_picker.is_none() {
            let built = self.ensure_mesh(!self.has_loaded_once).clone();
            self.cached_picker = Some(ScenePicker::from_mesh(&built));
        }
        self.cached_picker.get_or_insert_with(ScenePicker::default)
    }

    fn mark_mesh_dirty(&mut self, fit_camera: bool) {
        let built = self.rebuild_mesh();
        self.renderer
            .set_scene_mesh(built.clone(), self.state.sun.clone(), fit_camera);
        self.cached_mesh = Some(built);
        self.cached_picker = None;
    }

    fn resolve_render_camera(&self, camera_state_json: Option<&str>) -> PyResult<Camera3D> {
        match camera_state_json {
            Some(raw) if !raw.trim().is_empty() => {
                let state: CameraState = serde_json::from_str(raw).map_err(to_py_value_error)?;
                Camera3D::from_state(&state).map_err(to_py_value_error)
            }
            _ => Ok(self.renderer.camera.clone()),
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn build_rt_parts_and_config(
        &mut self,
        width: u32,
        height: u32,
        samples: u32,
        max_bounces: u32,
        tile_size: u32,
        exposure_ev: f32,
        tone_mapper: &str,
        seed: u64,
        max_threads: Option<usize>,
        sun_time_of_day: Option<f32>,
        sun_azimuth_deg: Option<f64>,
        sun_elevation_deg: Option<f64>,
        sky_turbidity: Option<f32>,
    ) -> PyResult<(BuiltSceneMesh, TextureLibrary, PickFilter, RenderConfig)> {
        let parsed_mapper = ToneMapper::parse(tone_mapper).map_err(to_py_value_error)?;
        let north_angle_deg = self.state.sun.north_angle_deg;
        let sun_cfg = match (sun_azimuth_deg, sun_elevation_deg) {
            (Some(az), Some(el)) => {
                if !az.is_finite() || !el.is_finite() {
                    return Err(PyValueError::new_err(
                        "sun_azimuth_deg and sun_elevation_deg must be finite",
                    ));
                }
                SunConfig::Angles {
                    north_angle_deg,
                    azimuth_deg: az.rem_euclid(360.0),
                    elevation_deg: el.clamp(-89.9, 89.9),
                }
            }
            (Some(_), None) | (None, Some(_)) => {
                return Err(PyValueError::new_err(
                    "Both sun_azimuth_deg and sun_elevation_deg must be provided together",
                ));
            }
            (None, None) => {
                if let Some(hour) = sun_time_of_day {
                    if !hour.is_finite() {
                        return Err(PyValueError::new_err("sun_time_of_day must be finite"));
                    }
                    SunConfig::TimeOfDay {
                        north_angle_deg,
                        hour: hour.clamp(5.0, 22.0),
                    }
                } else if let Some((az, el)) = self.renderer.sun_angles_override {
                    SunConfig::Angles {
                        north_angle_deg,
                        azimuth_deg: az,
                        elevation_deg: el,
                    }
                } else {
                    SunConfig::TimeOfDay {
                        north_angle_deg,
                        hour: self.renderer.time_of_day_hour,
                    }
                }
            }
        };
        let turbidity = match sky_turbidity {
            Some(t) => {
                if !t.is_finite() {
                    return Err(PyValueError::new_err("sky_turbidity must be finite"));
                }
                t.clamp(1.7, 10.0)
            }
            None => self.renderer.sky_turbidity.clamp(1.7, 10.0),
        };
        let built = self.ensure_mesh(!self.has_loaded_once).clone();
        let mut textures = TextureLibrary::new();
        for (tex_id, (tw, th, rgba)) in self.renderer.registered_textures() {
            textures
                .insert_rgba8(tex_id.clone(), *tw, *th, rgba.clone())
                .map_err(to_py_runtime_error)?;
        }
        let filter = self.renderer.active_pick_filter();
        let sky_cfg = SkyConfig {
            sun: sun_cfg,
            turbidity,
            ground_albedo: if self.renderer.ground_plane_enabled {
                [0.09, 0.15, 0.05]
            } else {
                SkyConfig::default().ground_albedo
            },
            ..SkyConfig::default()
        };
        let config = RenderConfig {
            width,
            height,
            samples,
            max_bounces,
            tile_size,
            tone_mapper: parsed_mapper,
            exposure_ev,
            ground_plane: self.renderer.ground_plane_enabled,
            max_threads,
            seed,
            sky: sky_cfg,
            ..RenderConfig::default()
        };
        Ok((built, textures, filter, config))
    }
}

#[pyclass]
pub struct PyRenderJob {
    inner: RenderJob,
}

#[pymethods]
impl PyRenderJob {
    fn width(&self) -> u32 {
        self.inner.width()
    }

    fn height(&self) -> u32 {
        self.inner.height()
    }

    fn effective_threads(&self) -> usize {
        self.inner.effective_threads()
    }

    fn poll_json(&self, py: Python<'_>) -> PyResult<String> {
        let progress = py.detach(|| self.inner.poll());
        serde_json::to_string(&progress).map_err(to_py_runtime_error)
    }

    #[pyo3(signature = (exposure_ev = None, tone_mapper = None, bloom_strength = 0.0, warmth = 0.0, contrast = 1.0))]
    fn copy_tonemapped_rgba<'py>(
        &self,
        py: Python<'py>,
        exposure_ev: Option<f32>,
        tone_mapper: Option<&str>,
        bloom_strength: f32,
        warmth: f32,
        contrast: f32,
    ) -> PyResult<Bound<'py, PyBytes>> {
        let ev = exposure_ev.unwrap_or_else(|| self.inner.default_exposure_ev());
        let mapper = match tone_mapper {
            Some(raw) => ToneMapper::parse(raw).map_err(to_py_value_error)?,
            None => self.inner.default_tone_mapper(),
        };
        let use_post =
            bloom_strength.abs() > 1e-4 || warmth.abs() > 1e-4 || (contrast - 1.0).abs() > 1e-4;
        let rgba = if use_post {
            let post = PostProcessSettings {
                exposure_ev: ev,
                tone_mapper: mapper,
                bloom_strength,
                warmth,
                contrast,
            };
            py.detach(|| self.inner.copy_tonemapped_rgba_post(&post))
        } else {
            py.detach(|| self.inner.copy_tonemapped_rgba(ev, mapper))
        };
        Ok(PyBytes::new(py, &rgba))
    }

    #[pyo3(signature = (clear_dirty = true))]
    fn copy_hdr_and_aov_f32_bytes<'py>(
        &self,
        py: Python<'py>,
        clear_dirty: bool,
    ) -> (
        Bound<'py, PyBytes>,
        Bound<'py, PyBytes>,
        Bound<'py, PyBytes>,
    ) {
        let (hdr, alb, nrm) = py.detach(|| self.inner.copy_hdr_and_aov_f32_bytes(clear_dirty));
        (
            PyBytes::new(py, &hdr),
            PyBytes::new(py, &alb),
            PyBytes::new(py, &nrm),
        )
    }

    fn cancel(&self) {
        self.inner.cancel();
    }

    fn wait_json(&mut self, py: Python<'_>) -> PyResult<String> {
        if let Some(handle) = self.inner.take_worker() {
            py.detach(move || {
                let _ = handle.join();
            });
        }
        serde_json::to_string(&self.inner.poll()).map_err(to_py_runtime_error)
    }
}

#[pymethods]
impl NativeSceneSession {
    #[new]
    fn new() -> Self {
        Self {
            state: SceneState::new(),
            renderer: GlRenderer::default(),
            assets: None,
            encoded_textures: HashMap::new(),
            cached_mesh: None,
            cached_picker: None,
            has_loaded_once: false,
        }
    }

    fn set_asset_root(&mut self, asset_root: &str) -> PyResult<usize> {
        let lib =
            AssetLibrary::load_from_dir(Path::new(asset_root)).map_err(to_py_runtime_error)?;
        let count = lib.manifest_len();
        self.assets = Some(lib);
        if self.has_loaded_once {
            self.mark_mesh_dirty(false);
        }
        Ok(count)
    }

    fn add_asset_root(&mut self, asset_root: &str) -> PyResult<usize> {
        let root_path = Path::new(asset_root);
        let (added, changed) = if let Some(ref mut lib) = self.assets {
            lib.add_asset_root_with_change_flag(root_path)
                .map_err(to_py_runtime_error)?
        } else {
            let lib = AssetLibrary::load_from_dir(root_path).map_err(to_py_runtime_error)?;
            let count = lib.manifest_len();
            self.assets = Some(lib);
            (count, count > 0)
        };
        if self.has_loaded_once && changed {
            self.mark_mesh_dirty(false);
        }
        Ok(added)
    }

    fn register_texture_rgba(
        &mut self,
        tex_id: &str,
        width: u32,
        height: u32,
        rgba: &[u8],
    ) -> PyResult<()> {
        self.renderer
            .register_texture_rgba(tex_id.to_string(), width, height, rgba.to_vec())
            .map_err(to_py_value_error)
    }

    fn register_encoded_texture(
        &mut self,
        tex_id: &str,
        mime_type: &str,
        data: &[u8],
    ) -> PyResult<()> {
        if tex_id.trim().is_empty() {
            return Err(PyValueError::new_err("Texture id cannot be empty"));
        }
        if data.is_empty() {
            return Err(PyValueError::new_err(
                "Encoded texture data cannot be empty",
            ));
        }
        if !matches!(mime_type, "image/png" | "image/jpeg") {
            return Err(PyValueError::new_err(format!(
                "Unsupported glTF image MIME type '{mime_type}'"
            )));
        }
        self.encoded_textures.insert(
            tex_id.to_string(),
            EncodedImage {
                mime_type: mime_type.to_string(),
                bytes: data.to_vec(),
            },
        );
        Ok(())
    }

    fn load_scene(&mut self, scene_json: &str) -> PyResult<String> {
        let scene: SceneIR = serde_json::from_str(scene_json).map_err(to_py_value_error)?;
        let active_level_missing = self
            .renderer
            .dollhouse_level_id
            .as_deref()
            .is_some_and(|active_lvl| !scene.levels.iter().any(|lvl| lvl.id == active_lvl));
        let summary = self.state.load_scene(scene).map_err(to_py_value_error)?;
        if active_level_missing {
            self.renderer.dollhouse_level_id = None;
        }
        self.renderer.sync_summary(&summary);
        let auto_fit = !self.has_loaded_once;
        self.has_loaded_once = true;
        self.mark_mesh_dirty(auto_fit);
        serde_json::to_string(&summary).map_err(to_py_value_error)
    }

    fn upsert_entities(&mut self, delta_json: &str) -> PyResult<String> {
        let delta: SceneDeltaIR = serde_json::from_str(delta_json).map_err(to_py_value_error)?;
        let summary = self.state.apply_delta(delta).map_err(to_py_value_error)?;
        self.renderer.sync_summary(&summary);
        self.mark_mesh_dirty(false);
        serde_json::to_string(&summary).map_err(to_py_value_error)
    }

    fn remove_entities(&mut self, ids: Vec<String>) -> PyResult<String> {
        let summary = self.state.remove_ids(&ids);
        self.renderer.sync_summary(&summary);
        self.mark_mesh_dirty(false);
        serde_json::to_string(&summary).map_err(to_py_value_error)
    }

    fn summary_json(&self) -> PyResult<String> {
        serde_json::to_string(&self.state.summary()).map_err(to_py_value_error)
    }

    fn entity_count(&self) -> usize {
        self.state.entity_count()
    }

    fn mesh_stats_json(&mut self) -> PyResult<String> {
        let stats = self.ensure_mesh(false).stats();
        serde_json::to_string(&stats).map_err(to_py_runtime_error)
    }

    fn export_glb(&mut self, output_path: &str) -> PyResult<usize> {
        let sun = self.state.sun.clone();
        let built = self.ensure_mesh(false).clone();
        let enc = (!self.encoded_textures.is_empty()).then_some(&self.encoded_textures);
        write_glb_file_with_textures(Path::new(output_path), &built, &sun, enc)
            .map_err(to_py_runtime_error)
    }

    fn export_obj(&mut self, output_path: &str) -> PyResult<usize> {
        let built = self.ensure_mesh(false).clone();
        write_obj_file(Path::new(output_path), &built).map_err(to_py_runtime_error)
    }

    fn init_gl(&mut self) -> PyResult<()> {
        self.ensure_mesh(!self.has_loaded_once);
        self.renderer.init_gl().map_err(to_py_runtime_error)
    }

    fn destroy_gl(&mut self) {
        self.renderer.destroy_gl();
    }

    fn resize_gl(&mut self, width: u32, height: u32) {
        self.renderer.resize(width, height);
    }

    fn render_gl(&mut self) -> PyResult<()> {
        self.renderer.render_gl().map_err(to_py_runtime_error)
    }

    fn set_camera_mode(&mut self, mode: &str) -> PyResult<()> {
        let parsed = match mode.trim().to_lowercase().as_str() {
            "orbit" => CameraMode::Orbit,
            "walk" | "walkthrough" => CameraMode::Walkthrough,
            other => {
                return Err(PyValueError::new_err(format!(
                    "Unknown camera mode '{other}'"
                )))
            }
        };
        self.renderer.camera.set_mode(parsed);
        Ok(())
    }

    fn orbit_drag(&mut self, dx: f32, dy: f32) {
        self.renderer.camera.orbit_drag(dx, dy);
    }

    fn pan_drag(&mut self, dx: f32, dy: f32) {
        self.renderer.camera.pan_drag(dx, dy);
    }

    fn zoom_scroll(&mut self, delta: f32) {
        self.renderer.camera.zoom_scroll(delta);
    }

    fn walk_move(&mut self, forward: f32, right: f32, up: f32) {
        self.renderer.camera.walk_move(forward, right, up);
    }

    fn set_camera_preset(&mut self, preset: &str) -> PyResult<()> {
        let parsed = CameraPreset::parse(preset).map_err(to_py_value_error)?;
        self.renderer.set_camera_preset(parsed);
        Ok(())
    }

    fn fit_scene(&mut self) {
        self.renderer.fit_scene();
    }

    fn get_camera_state_json(&self) -> PyResult<String> {
        serde_json::to_string(&self.renderer.camera.to_state()).map_err(to_py_runtime_error)
    }

    fn set_camera_state_json(&mut self, state_json: &str) -> PyResult<()> {
        let state: CameraState = serde_json::from_str(state_json).map_err(to_py_value_error)?;
        self.renderer.camera = Camera3D::from_state(&state).map_err(to_py_value_error)?;
        Ok(())
    }

    fn jump_to_room(&mut self, x_m: f32, y_m: f32, floor_z_m: f32) {
        self.renderer.camera.jump_to_point(x_m, y_m, floor_z_m);
    }

    fn set_render_style(&mut self, style: &str) -> PyResult<()> {
        let parsed = RenderStyle::parse(style).map_err(to_py_value_error)?;
        self.renderer.render_style = parsed;
        Ok(())
    }

    fn set_ghost_shell(&mut self, enabled: bool) {
        self.renderer.ghost_shell = enabled;
    }

    fn set_time_of_day(&mut self, hour: f32) {
        self.renderer.sun_angles_override = None;
        self.renderer.time_of_day_hour = hour.clamp(5.0, 22.0);
    }

    #[pyo3(signature = (azimuth_deg = None, elevation_deg = None))]
    fn set_sun_angles(
        &mut self,
        azimuth_deg: Option<f64>,
        elevation_deg: Option<f64>,
    ) -> PyResult<()> {
        match (azimuth_deg, elevation_deg) {
            (Some(az), Some(el)) => {
                if !az.is_finite() || !el.is_finite() {
                    return Err(PyValueError::new_err(
                        "azimuth_deg and elevation_deg must be finite",
                    ));
                }
                self.renderer.sun_angles_override =
                    Some((az.rem_euclid(360.0), el.clamp(-89.9, 89.9)));
                Ok(())
            }
            (None, None) => {
                self.renderer.sun_angles_override = None;
                Ok(())
            }
            _ => Err(PyValueError::new_err(
                "Both azimuth_deg and elevation_deg must be provided together",
            )),
        }
    }

    fn set_sky_turbidity(&mut self, turbidity: f32) -> PyResult<()> {
        if !turbidity.is_finite() {
            return Err(PyValueError::new_err("turbidity must be finite"));
        }
        self.renderer.sky_turbidity = turbidity.clamp(1.7, 10.0);
        Ok(())
    }

    fn active_sun_direction(&self) -> [f32; 3] {
        self.renderer.active_sun_direction().to_array()
    }

    fn set_dollhouse_level(&mut self, level_id: Option<String>) {
        self.renderer.dollhouse_level_id = level_id.filter(|s| !s.is_empty());
    }

    fn set_auto_hide_roofs(&mut self, enabled: bool) {
        self.renderer.auto_hide_roofs = enabled;
    }

    fn set_section_plane(
        &mut self,
        enabled: bool,
        normal: [f32; 3],
        offset_m: f32,
        show_plane: bool,
    ) -> PyResult<()> {
        if !enabled {
            self.renderer.section_plane = None;
            return Ok(());
        }
        let plane = SectionPlane::new(normal, offset_m, show_plane).map_err(to_py_value_error)?;
        self.renderer.section_plane = Some(plane);
        Ok(())
    }

    fn clear_section_plane(&mut self) {
        self.renderer.section_plane = None;
    }

    fn project_world_point(&self, x_m: f32, y_m: f32, z_m: f32) -> Option<(f32, f32, f32)> {
        let p = self.renderer.project_world_point([x_m, y_m, z_m])?;
        Some((p[0], p[1], p[2]))
    }

    fn scene_bounds(&self) -> ((f32, f32, f32), (f32, f32, f32)) {
        let bmin = self.renderer.bounds_min;
        let bmax = self.renderer.bounds_max;
        ((bmin[0], bmin[1], bmin[2]), (bmax[0], bmax[1], bmax[2]))
    }

    fn set_ssao_enabled(&mut self, enabled: bool) {
        self.renderer.ssao_enabled = enabled;
    }

    fn ssao_enabled(&self) -> bool {
        self.renderer.ssao_enabled
    }

    fn set_ground_plane_enabled(&mut self, enabled: bool) {
        self.renderer.ground_plane_enabled = enabled;
    }

    fn ground_plane_enabled(&self) -> bool {
        self.renderer.ground_plane_enabled
    }

    fn set_render_quality(&mut self, quality: &str) -> PyResult<()> {
        self.renderer.render_quality = RenderQuality::parse(quality).map_err(to_py_value_error)?;
        Ok(())
    }

    fn set_exposure_ev(&mut self, ev: f32) {
        if ev.is_finite() {
            self.renderer.exposure_ev = ev.clamp(-4.0, 4.0);
        }
    }

    fn set_tone_mapper(&mut self, mapper: &str) -> PyResult<()> {
        let parsed = ToneMapper::parse(mapper).map_err(to_py_value_error)?;
        self.renderer.tone_mapper = match parsed {
            ToneMapper::AgX => "agx",
            ToneMapper::Reinhard => "reinhard",
            ToneMapper::AcesFilmic => "aces",
        }
        .to_string();
        Ok(())
    }

    fn set_crease_strength(&mut self, strength: f32) {
        if strength.is_finite() {
            self.renderer.crease_strength = strength.clamp(0.0, 1.0);
        }
    }

    fn set_two_point_perspective(&mut self, enabled: bool) {
        self.renderer.camera.two_point_perspective = enabled;
    }

    fn set_interior_light_boost(&mut self, boost: f32) {
        if boost.is_finite() {
            self.renderer.interior_light_boost = boost.clamp(0.0, 4.0);
        }
    }

    fn render_offscreen_rgba<'py>(
        &mut self,
        py: Python<'py>,
        width: u32,
        height: u32,
    ) -> PyResult<Bound<'py, PyBytes>> {
        self.ensure_mesh(!self.has_loaded_once);
        let img = self
            .renderer
            .render_offscreen_rgba(width, height)
            .map_err(to_py_runtime_error)?;
        Ok(PyBytes::new(py, &img.rgba))
    }

    #[pyo3(signature = (width, height, shadows = true))]
    fn render_software_rgba<'py>(
        &mut self,
        py: Python<'py>,
        width: u32,
        height: u32,
        shadows: bool,
    ) -> PyResult<Bound<'py, PyBytes>> {
        self.ensure_mesh(!self.has_loaded_once);
        let img = self
            .renderer
            .render_software_rgba(width, height, shadows)
            .map_err(to_py_runtime_error)?;
        Ok(PyBytes::new(py, &img.rgba))
    }

    #[pyo3(signature = (width, height, samples = 8, max_bounces = 4, exposure_ev = 0.0, tone_mapper = "aces", seed = 0, max_threads = None, sun_time_of_day = None, sun_azimuth_deg = None, sun_elevation_deg = None, sky_turbidity = None, camera_state_json = None, interior_light_boost = 1.0, two_point_perspective = None))]
    #[allow(clippy::too_many_arguments)]
    fn render_raytrace_rgba<'py>(
        &mut self,
        py: Python<'py>,
        width: u32,
        height: u32,
        samples: u32,
        max_bounces: u32,
        exposure_ev: f32,
        tone_mapper: &str,
        seed: u64,
        max_threads: Option<usize>,
        sun_time_of_day: Option<f32>,
        sun_azimuth_deg: Option<f64>,
        sun_elevation_deg: Option<f64>,
        sky_turbidity: Option<f32>,
        camera_state_json: Option<&str>,
        interior_light_boost: f32,
        two_point_perspective: Option<bool>,
    ) -> PyResult<Bound<'py, PyBytes>> {
        let mut camera = self.resolve_render_camera(camera_state_json)?;
        if let Some(tp) = two_point_perspective {
            camera.two_point_perspective = tp;
        }
        let (built, textures, filter, mut config) = self.build_rt_parts_and_config(
            width,
            height,
            samples,
            max_bounces,
            32,
            exposure_ev,
            tone_mapper,
            seed,
            max_threads,
            sun_time_of_day,
            sun_azimuth_deg,
            sun_elevation_deg,
            sky_turbidity,
        )?;
        config.interior_light_boost = interior_light_boost.clamp(0.0, 4.0);
        let out = py
            .detach(move || {
                let rt_scene = RtScene::new(built, textures, filter);
                rt_render_image(&rt_scene, &camera, &config)
            })
            .map_err(to_py_runtime_error)?;
        Ok(PyBytes::new(py, &out.rgba8))
    }

    #[pyo3(signature = (width, height, samples = 32, max_bounces = 4, tile_size = 32, exposure_ev = 0.0, tone_mapper = "aces", seed = 0, max_threads = None, sun_time_of_day = None, sun_azimuth_deg = None, sun_elevation_deg = None, sky_turbidity = None, camera_state_json = None, interior_light_boost = 1.0, two_point_perspective = None))]
    #[allow(clippy::too_many_arguments)]
    fn start_photo_render(
        &mut self,
        width: u32,
        height: u32,
        samples: u32,
        max_bounces: u32,
        tile_size: u32,
        exposure_ev: f32,
        tone_mapper: &str,
        seed: u64,
        max_threads: Option<usize>,
        sun_time_of_day: Option<f32>,
        sun_azimuth_deg: Option<f64>,
        sun_elevation_deg: Option<f64>,
        sky_turbidity: Option<f32>,
        camera_state_json: Option<&str>,
        interior_light_boost: f32,
        two_point_perspective: Option<bool>,
    ) -> PyResult<PyRenderJob> {
        let mut camera = self.resolve_render_camera(camera_state_json)?;
        if let Some(tp) = two_point_perspective {
            camera.two_point_perspective = tp;
        }
        let (built, textures, filter, mut config) = self.build_rt_parts_and_config(
            width,
            height,
            samples,
            max_bounces,
            tile_size,
            exposure_ev,
            tone_mapper,
            seed,
            max_threads,
            sun_time_of_day,
            sun_azimuth_deg,
            sun_elevation_deg,
            sky_turbidity,
        )?;
        config.interior_light_boost = interior_light_boost.clamp(0.0, 4.0);
        let job = RenderJob::start_from_parts(built, textures, filter, camera, config)
            .map_err(to_py_runtime_error)?;
        Ok(PyRenderJob { inner: job })
    }

    fn screen_ray(&self, ndc_x: f32, ndc_y: f32) -> ([f32; 3], [f32; 3]) {
        let (origin, dir) = self.renderer.screen_ray(ndc_x, ndc_y);
        (origin.to_array(), dir.to_array())
    }

    fn pick_screen(&mut self, ndc_x: f32, ndc_y: f32) -> PyResult<Option<String>> {
        let (origin, dir) = self.renderer.screen_ray(ndc_x, ndc_y);
        let filter = self.renderer.active_pick_filter();
        let hit = self.ensure_picker().pick_ray(origin, dir, &filter);
        hit.map(|h| serde_json::to_string(&h).map_err(to_py_runtime_error))
            .transpose()
    }

    fn pick_ray(&mut self, origin: [f32; 3], direction: [f32; 3]) -> PyResult<Option<String>> {
        let filter = self.renderer.active_pick_filter();
        let hit = self
            .ensure_picker()
            .pick_ray_coords(origin, direction, &filter);
        hit.map(|h| serde_json::to_string(&h).map_err(to_py_runtime_error))
            .transpose()
    }

    fn set_selected_entities(&mut self, entity_ids: Vec<String>) {
        self.renderer.selected_entity_ids = entity_ids;
    }

    fn set_hovered_entity(
        &mut self,
        entity_id: Option<String>,
        sub_part: Option<String>,
        sub_part_only: bool,
    ) {
        self.renderer.hovered_entity_id = entity_id.filter(|s| !s.is_empty());
        self.renderer.hovered_sub_part = sub_part.filter(|s| !s.is_empty());
        self.renderer.hover_sub_part_only = sub_part_only;
    }

    fn set_transform_preview(
        &mut self,
        entity_id: String,
        pivot_m: [f32; 3],
        delta_pos_m: [f32; 3],
        delta_rot_z_rad: f32,
    ) {
        self.renderer
            .set_transform_preview(entity_id, pivot_m, delta_pos_m, delta_rot_z_rad);
    }

    fn clear_transform_preview(&mut self) {
        self.renderer.transform_preview = None;
    }
}

#[pymodule]
fn _native_3d(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("NATIVE_3D_VERSION", env!("CARGO_PKG_VERSION"))?;
    m.add("SCHEMA_VERSION", SCENE_IR_SCHEMA_VERSION)?;
    m.add_function(wrap_pyfunction!(echo_scene_ir, m)?)?;
    m.add_function(wrap_pyfunction!(summarize_scene_ir, m)?)?;
    m.add_function(wrap_pyfunction!(scene_mesh_stats, m)?)?;
    m.add_function(wrap_pyfunction!(export_scene_glb, m)?)?;
    m.add_function(wrap_pyfunction!(export_scene_obj, m)?)?;
    m.add_function(wrap_pyfunction!(benchmark_scene_bvh, m)?)?;
    m.add_function(wrap_pyfunction!(inspect_3d_asset, m)?)?;
    m.add_function(wrap_pyfunction!(import_3d_asset_to_glb, m)?)?;
    m.add_function(wrap_pyfunction!(inspect_3d_asset_with_options, m)?)?;
    m.add_function(wrap_pyfunction!(import_3d_asset_with_options, m)?)?;
    m.add_function(wrap_pyfunction!(rt_thread_info, m)?)?;
    m.add_class::<NativeSceneSession>()?;
    m.add_class::<PyRenderJob>()?;
    Ok(())
}
