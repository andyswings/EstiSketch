//! OpenGL 3.3 Core stylized architectural renderer cleanly decoupled from Python/PyO3.

pub mod camera;
pub mod loader;
pub mod offscreen;
pub mod shaders;
pub mod software;

use std::collections::{HashMap, HashSet};
use std::num::NonZeroU32;

use estisketch_3d_core::{
    is_part_visible, sun_direction_from_compass, sun_direction_from_time, BuiltSceneMesh,
    LevelBounds, MaterialDef, MaterialStyle, PickFilter, SceneSummary, SectionPlane, SunIR,
};
use glam::{Mat4, Vec3};
use glow::HasContext;

pub use camera::{Camera3D, CameraMode, CameraPreset};
pub use offscreen::{render_offscreen, OffscreenImage};
pub use software::render_software;

type TexturePayload = (u32, u32, Vec<u8>);

const SHADOW_MAP_SIZE: i32 = 2048;
const MAX_POINT_LIGHTS: usize = 32;

/// Visual presentation style selectable from the 3D viewport overlay bar.
#[derive(Copy, Clone, Debug, PartialEq, Eq)]
pub enum RenderStyle {
    Textured = 0,
    Clay = 1,
    Sketch = 2,
    XRay = 3,
}

impl RenderStyle {
    /// Parse a style identifier (`textured`, `clay`, `sketch`, `xray`).
    pub fn parse(name: &str) -> Result<Self, String> {
        match name.trim().to_lowercase().as_str() {
            "textured" | "default" => Ok(Self::Textured),
            "clay" | "white_model" => Ok(Self::Clay),
            "sketch" | "blueprint" => Ok(Self::Sketch),
            "xray" | "x-ray" | "ghosted" => Ok(Self::XRay),
            other => Err(format!("Unknown render style '{other}'")),
        }
    }
}

/// Real-time 3D rendering quality tier controlling shadows, SSAO, bloom, and haze.
#[derive(Copy, Clone, Debug, Default, PartialEq, Eq)]
pub enum RenderQuality {
    /// Fastest preset for integrated GPUs (FXAA + ACES + 4-tap PCF; SSAO & bloom off).
    Performance = 0,
    /// Balanced preset (FXAA + ACES + SSAO + dynamic sky & haze + 9-tap PCF).
    Standard = 1,
    /// Full Studio preset (16-tap rotated Poisson shadows, emissive bloom, full reflections).
    #[default]
    Studio = 2,
}

impl RenderQuality {
    /// Parse a quality tier identifier case-insensitively (`performance`, `standard`, `studio`).
    pub fn parse(name: &str) -> Result<Self, String> {
        match name.trim().to_lowercase().as_str() {
            "performance" | "perf" | "fast" | "low" => Ok(Self::Performance),
            "standard" | "balanced" | "medium" => Ok(Self::Standard),
            "studio" | "high" | "ultra" => Ok(Self::Studio),
            other => Err(format!("Unknown render quality '{other}'")),
        }
    }

    /// Return the canonical lowercase preset key.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Performance => "performance",
            Self::Standard => "standard",
            Self::Studio => "studio",
        }
    }
}

/// Lightweight renderer state snapshot usable without a live GL context.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RendererStatus {
    pub backend: &'static str,
    pub viewport_width: u32,
    pub viewport_height: u32,
    pub entity_count: usize,
    pub gl_initialized: bool,
}

/// Live GPU-side model matrix override used during 60 FPS drag/rotation previews.
#[derive(Clone, Debug, PartialEq)]
pub struct TransformPreview {
    /// Target `SceneIR` entity identifier being transformed.
    pub entity_id: String,
    /// Rotation pivot in world **meters** (Z-up).
    pub pivot_m: Vec3,
    /// Translation offset from initial state in **meters**.
    pub delta_pos_m: Vec3,
    /// Rotation delta around Z axis in **radians**.
    pub delta_rot_z_rad: f32,
}

impl TransformPreview {
    /// Compute the world model matrix applying rotation around `pivot_m` followed by translation.
    pub fn model_matrix(&self) -> Mat4 {
        Mat4::from_translation(self.pivot_m + self.delta_pos_m)
            * Mat4::from_rotation_z(self.delta_rot_z_rad)
            * Mat4::from_translation(-self.pivot_m)
    }
}

struct GpuPart {
    vao: glow::VertexArray,
    vbo: glow::Buffer,
    ebo: glow::Buffer,
    index_count: i32,
    entity_id: String,
    sub_part: String,
    level_id: String,
    is_roof_or_ceiling: bool,
    is_wall: bool,
    z_min_m: f32,
    z_max_m: f32,
    material: MaterialDef,
}

#[derive(Clone, Debug, PartialEq)]
struct GpuPointLight {
    level_id: String,
    is_roof_or_ceiling: bool,
    z_min_m: f32,
    z_max_m: f32,
    pos: Vec3,
    color: Vec3,
    range_m: f32,
}

struct PostTargets {
    width: u32,
    height: u32,
    scene_fbo: glow::Framebuffer,
    scene_color_tex: glow::Texture,
    scene_normal_tex: glow::Texture,
    scene_depth_tex: glow::Texture,
    ssao_fbo: glow::Framebuffer,
    ssao_tex: glow::Texture,
    ssao_blur_fbo: glow::Framebuffer,
    ssao_blur_tex: glow::Texture,
    bloom_fbo_a: glow::Framebuffer,
    bloom_tex_a: glow::Texture,
    bloom_fbo_b: glow::Framebuffer,
    bloom_tex_b: glow::Texture,
}

unsafe fn create_tex_2d(
    gl: &glow::Context,
    internal_fmt: i32,
    width: i32,
    height: i32,
    format: u32,
    ty: u32,
    filter: i32,
) -> Result<glow::Texture, String> {
    let tex = gl
        .create_texture()
        .map_err(|e| format!("create post texture: {e}"))?;
    gl.bind_texture(glow::TEXTURE_2D, Some(tex));
    gl.tex_image_2d(
        glow::TEXTURE_2D,
        0,
        internal_fmt,
        width,
        height,
        0,
        format,
        ty,
        None,
    );
    gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_MIN_FILTER, filter);
    gl.tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_MAG_FILTER, filter);
    gl.tex_parameter_i32(
        glow::TEXTURE_2D,
        glow::TEXTURE_WRAP_S,
        glow::CLAMP_TO_EDGE as i32,
    );
    gl.tex_parameter_i32(
        glow::TEXTURE_2D,
        glow::TEXTURE_WRAP_T,
        glow::CLAMP_TO_EDGE as i32,
    );
    gl.bind_texture(glow::TEXTURE_2D, None);
    Ok(tex)
}

impl PostTargets {
    fn create(gl: &glow::Context, width: u32, height: u32) -> Result<Self, String> {
        let w = width.max(1);
        let h = height.max(1);
        let hw = (w / 2).max(1);
        let hh = (h / 2).max(1);

        // SAFETY: Valid active OpenGL 3.3 context; all FBOs/textures are tracked in `PostTargets`
        // and explicitly destroyed on resize or GL teardown.
        unsafe {
            let raw_prev_fbo = gl.get_parameter_i32(glow::FRAMEBUFFER_BINDING) as u32;
            let prev_fbo = NonZeroU32::new(raw_prev_fbo).map(glow::NativeFramebuffer);

            let mut scene_color_tex = create_tex_2d(
                gl,
                glow::RGBA16F as i32,
                w as i32,
                h as i32,
                glow::RGBA,
                glow::HALF_FLOAT,
                glow::LINEAR as i32,
            )?;
            let scene_normal_tex = create_tex_2d(
                gl,
                glow::RGBA16F as i32,
                w as i32,
                h as i32,
                glow::RGBA,
                glow::HALF_FLOAT,
                glow::NEAREST as i32,
            )?;
            let scene_depth_tex = create_tex_2d(
                gl,
                glow::DEPTH_COMPONENT24 as i32,
                w as i32,
                h as i32,
                glow::DEPTH_COMPONENT,
                glow::UNSIGNED_INT,
                glow::NEAREST as i32,
            )?;
            let scene_fbo = gl
                .create_framebuffer()
                .map_err(|e| format!("create scene fbo: {e}"))?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(scene_fbo));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT0,
                glow::TEXTURE_2D,
                Some(scene_color_tex),
                0,
            );
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT1,
                glow::TEXTURE_2D,
                Some(scene_normal_tex),
                0,
            );
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::DEPTH_ATTACHMENT,
                glow::TEXTURE_2D,
                Some(scene_depth_tex),
                0,
            );
            gl.draw_buffers(&[glow::COLOR_ATTACHMENT0, glow::COLOR_ATTACHMENT1]);
            let mut scene_status = gl.check_framebuffer_status(glow::FRAMEBUFFER);
            // Fall back to RGBA8 on constrained GL drivers rejecting RGBA16F color attachment
            if scene_status != glow::FRAMEBUFFER_COMPLETE {
                gl.delete_texture(scene_color_tex);
                scene_color_tex = create_tex_2d(
                    gl,
                    glow::RGBA8 as i32,
                    w as i32,
                    h as i32,
                    glow::RGBA,
                    glow::UNSIGNED_BYTE,
                    glow::LINEAR as i32,
                )?;
                gl.framebuffer_texture_2d(
                    glow::FRAMEBUFFER,
                    glow::COLOR_ATTACHMENT0,
                    glow::TEXTURE_2D,
                    Some(scene_color_tex),
                    0,
                );
                scene_status = gl.check_framebuffer_status(glow::FRAMEBUFFER);
            }

            let ssao_tex = create_tex_2d(
                gl,
                glow::R8 as i32,
                hw as i32,
                hh as i32,
                glow::RED,
                glow::UNSIGNED_BYTE,
                glow::LINEAR as i32,
            )?;
            let ssao_fbo = gl
                .create_framebuffer()
                .map_err(|e| format!("create ssao fbo: {e}"))?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(ssao_fbo));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT0,
                glow::TEXTURE_2D,
                Some(ssao_tex),
                0,
            );
            let ssao_status = gl.check_framebuffer_status(glow::FRAMEBUFFER);

            let ssao_blur_tex = create_tex_2d(
                gl,
                glow::R8 as i32,
                hw as i32,
                hh as i32,
                glow::RED,
                glow::UNSIGNED_BYTE,
                glow::LINEAR as i32,
            )?;
            let ssao_blur_fbo = gl
                .create_framebuffer()
                .map_err(|e| format!("create ssao blur fbo: {e}"))?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(ssao_blur_fbo));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT0,
                glow::TEXTURE_2D,
                Some(ssao_blur_tex),
                0,
            );
            let blur_status = gl.check_framebuffer_status(glow::FRAMEBUFFER);

            let bloom_tex_a = create_tex_2d(
                gl,
                glow::RGBA16F as i32,
                hw as i32,
                hh as i32,
                glow::RGBA,
                glow::HALF_FLOAT,
                glow::LINEAR as i32,
            )?;
            let bloom_fbo_a = gl
                .create_framebuffer()
                .map_err(|e| format!("create bloom fbo a: {e}"))?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(bloom_fbo_a));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT0,
                glow::TEXTURE_2D,
                Some(bloom_tex_a),
                0,
            );
            let bloom_a_status = gl.check_framebuffer_status(glow::FRAMEBUFFER);

            let bloom_tex_b = create_tex_2d(
                gl,
                glow::RGBA16F as i32,
                hw as i32,
                hh as i32,
                glow::RGBA,
                glow::HALF_FLOAT,
                glow::LINEAR as i32,
            )?;
            let bloom_fbo_b = gl
                .create_framebuffer()
                .map_err(|e| format!("create bloom fbo b: {e}"))?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(bloom_fbo_b));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::COLOR_ATTACHMENT0,
                glow::TEXTURE_2D,
                Some(bloom_tex_b),
                0,
            );
            let bloom_b_status = gl.check_framebuffer_status(glow::FRAMEBUFFER);
            gl.bind_framebuffer(glow::FRAMEBUFFER, prev_fbo);

            let out = Self {
                width: w,
                height: h,
                scene_fbo,
                scene_color_tex,
                scene_normal_tex,
                scene_depth_tex,
                ssao_fbo,
                ssao_tex,
                ssao_blur_fbo,
                ssao_blur_tex,
                bloom_fbo_a,
                bloom_tex_a,
                bloom_fbo_b,
                bloom_tex_b,
            };
            if scene_status != glow::FRAMEBUFFER_COMPLETE
                || ssao_status != glow::FRAMEBUFFER_COMPLETE
                || blur_status != glow::FRAMEBUFFER_COMPLETE
                || bloom_a_status != glow::FRAMEBUFFER_COMPLETE
                || bloom_b_status != glow::FRAMEBUFFER_COMPLETE
            {
                out.destroy(gl);
                return Err(format!(
                    "Incomplete post-process framebuffer (scene=0x{scene_status:x}, ssao=0x{ssao_status:x}, blur=0x{blur_status:x}, bloom_a=0x{bloom_a_status:x}, bloom_b=0x{bloom_b_status:x})"
                ));
            }
            Ok(out)
        }
    }

    fn destroy(self, gl: &glow::Context) {
        // SAFETY: Valid GL context owns all FBOs and textures stored in `PostTargets`.
        unsafe {
            gl.delete_framebuffer(self.scene_fbo);
            gl.delete_framebuffer(self.ssao_fbo);
            gl.delete_framebuffer(self.ssao_blur_fbo);
            gl.delete_framebuffer(self.bloom_fbo_a);
            gl.delete_framebuffer(self.bloom_fbo_b);
            gl.delete_texture(self.scene_color_tex);
            gl.delete_texture(self.scene_normal_tex);
            gl.delete_texture(self.scene_depth_tex);
            gl.delete_texture(self.ssao_tex);
            gl.delete_texture(self.ssao_blur_tex);
            gl.delete_texture(self.bloom_tex_a);
            gl.delete_texture(self.bloom_tex_b);
        }
    }
}

fn collect_needed_texture_ids(parts: &[GpuPart], include_ground: bool) -> HashSet<String> {
    let mut ids = HashSet::new();
    if include_ground {
        ids.insert("builtin/grass/albedo".to_string());
        ids.insert("builtin/grass/normal".to_string());
        ids.insert("builtin/grass/roughness".to_string());
    }
    for part in parts {
        if let Some(ref tex_id) = part.material.albedo_texture {
            ids.insert(tex_id.clone());
        }
        if let Some(ref tex_id) = part.material.normal_texture {
            ids.insert(tex_id.clone());
        }
        if let Some(ref tex_id) = part.material.roughness_texture {
            ids.insert(tex_id.clone());
        }
    }
    ids
}

struct GlGpuState {
    gl: glow::Context,
    shadow_prog: glow::Program,
    sky_prog: glow::Program,
    ground_prog: glow::Program,
    scene_prog: glow::Program,
    ssao_prog: glow::Program,
    ssao_blur_prog: glow::Program,
    bloom_extract_prog: glow::Program,
    bloom_blur_prog: glow::Program,
    composite_prog: glow::Program,
    shadow_fbo: glow::Framebuffer,
    shadow_tex: glow::Texture,
    sky_vao: glow::VertexArray,
    ground_vao: glow::VertexArray,
    ground_vbo: glow::Buffer,
    ground_ebo: glow::Buffer,
    post: Option<PostTargets>,
    parts: Vec<GpuPart>,
    point_lights: Vec<GpuPointLight>,
    textures: HashMap<String, glow::Texture>,
    max_anisotropy: f32,
}

impl GlGpuState {
    fn init() -> Result<Self, String> {
        let gl = loader::load_gl_context()?;
        let shadow_prog = compile_program(&gl, shaders::SHADOW_VERT, shaders::SHADOW_FRAG)?;
        let sky_prog = compile_program(&gl, shaders::SKY_VERT, shaders::SKY_FRAG)?;
        let ground_prog = compile_program(&gl, shaders::GROUND_VERT, shaders::GROUND_FRAG)?;
        let scene_prog = compile_program(&gl, shaders::SCENE_VERT, shaders::SCENE_FRAG)?;
        let ssao_prog = compile_program(&gl, shaders::POST_VERT, shaders::SSAO_FRAG)?;
        let ssao_blur_prog = compile_program(&gl, shaders::POST_VERT, shaders::SSAO_BLUR_FRAG)?;
        let bloom_extract_prog =
            compile_program(&gl, shaders::POST_VERT, shaders::BLOOM_EXTRACT_FRAG)?;
        let bloom_blur_prog = compile_program(&gl, shaders::POST_VERT, shaders::BLOOM_BLUR_FRAG)?;
        let composite_prog = compile_program(&gl, shaders::POST_VERT, shaders::COMPOSITE_FRAG)?;

        // SAFETY: Active GL 3.3 context is current inside Gtk.GLArea realize; resources are
        // explicitly released in `Self::destroy` on unrealize.
        unsafe {
            let raw_prev_fbo = gl.get_parameter_i32(glow::FRAMEBUFFER_BINDING) as u32;
            let prev_fbo = NonZeroU32::new(raw_prev_fbo).map(glow::NativeFramebuffer);

            let shadow_tex = gl
                .create_texture()
                .map_err(|e| format!("create shadow tex: {e}"))?;
            gl.bind_texture(glow::TEXTURE_2D, Some(shadow_tex));
            gl.tex_image_2d(
                glow::TEXTURE_2D,
                0,
                glow::DEPTH_COMPONENT24 as i32,
                SHADOW_MAP_SIZE,
                SHADOW_MAP_SIZE,
                0,
                glow::DEPTH_COMPONENT,
                glow::UNSIGNED_INT,
                None,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_MIN_FILTER,
                glow::NEAREST as i32,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_MAG_FILTER,
                glow::NEAREST as i32,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_WRAP_S,
                glow::CLAMP_TO_BORDER as i32,
            );
            gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_WRAP_T,
                glow::CLAMP_TO_BORDER as i32,
            );
            gl.tex_parameter_f32_slice(
                glow::TEXTURE_2D,
                glow::TEXTURE_BORDER_COLOR,
                &[1.0, 1.0, 1.0, 1.0],
            );

            let shadow_fbo = gl
                .create_framebuffer()
                .map_err(|e| format!("create shadow fbo: {e}"))?;
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(shadow_fbo));
            gl.framebuffer_texture_2d(
                glow::FRAMEBUFFER,
                glow::DEPTH_ATTACHMENT,
                glow::TEXTURE_2D,
                Some(shadow_tex),
                0,
            );
            gl.draw_buffer(glow::NONE);
            gl.read_buffer(glow::NONE);
            gl.bind_framebuffer(glow::FRAMEBUFFER, prev_fbo);
            gl.bind_texture(glow::TEXTURE_2D, None);

            let sky_vao = gl
                .create_vertex_array()
                .map_err(|e| format!("create sky vao: {e}"))?;

            let ground_vao = gl
                .create_vertex_array()
                .map_err(|e| format!("create ground vao: {e}"))?;
            let ground_vbo = gl
                .create_buffer()
                .map_err(|e| format!("create ground vbo: {e}"))?;
            let ground_ebo = gl
                .create_buffer()
                .map_err(|e| format!("create ground ebo: {e}"))?;
            let ground_verts: [f32; 8] = [-1.0, -1.0, 1.0, -1.0, 1.0, 1.0, -1.0, 1.0];
            let ground_indices: [u32; 6] = [0, 1, 2, 0, 2, 3];
            gl.bind_vertex_array(Some(ground_vao));
            gl.bind_buffer(glow::ARRAY_BUFFER, Some(ground_vbo));
            gl.buffer_data_u8_slice(
                glow::ARRAY_BUFFER,
                bytemuck::cast_slice(&ground_verts),
                glow::STATIC_DRAW,
            );
            gl.bind_buffer(glow::ELEMENT_ARRAY_BUFFER, Some(ground_ebo));
            gl.buffer_data_u8_slice(
                glow::ELEMENT_ARRAY_BUFFER,
                bytemuck::cast_slice(&ground_indices),
                glow::STATIC_DRAW,
            );
            gl.enable_vertex_attrib_array(0);
            gl.vertex_attrib_pointer_f32(0, 2, glow::FLOAT, false, 8, 0);
            gl.bind_vertex_array(None);

            let exts = gl.supported_extensions();
            let ver = gl.version();
            let has_aniso = exts.contains("GL_EXT_texture_filter_anisotropic")
                || exts.contains("GL_ARB_texture_filter_anisotropic")
                || ver.major > 4
                || (ver.major == 4 && ver.minor >= 6);
            let max_anisotropy = if has_aniso {
                gl.get_parameter_f32(glow::MAX_TEXTURE_MAX_ANISOTROPY_EXT)
                    .clamp(1.0, 16.0)
            } else {
                1.0
            };

            Ok(Self {
                gl,
                shadow_prog,
                sky_prog,
                ground_prog,
                scene_prog,
                ssao_prog,
                ssao_blur_prog,
                bloom_extract_prog,
                bloom_blur_prog,
                composite_prog,
                shadow_fbo,
                shadow_tex,
                sky_vao,
                ground_vao,
                ground_vbo,
                ground_ebo,
                post: None,
                parts: Vec::new(),
                point_lights: Vec::new(),
                textures: HashMap::new(),
                max_anisotropy,
            })
        }
    }

    fn upload_mesh(&mut self, mesh: &BuiltSceneMesh) -> Result<(), String> {
        self.clear_parts();
        self.point_lights = extract_point_lights(mesh);
        let stride = std::mem::size_of::<estisketch_3d_core::Vertex>() as i32;
        for part in &mesh.parts {
            if part.vertices.is_empty() || part.indices.is_empty() {
                continue;
            }
            // SAFETY: Valid current GL context; vertex/index byte slices match POD structs.
            unsafe {
                let vao = self
                    .gl
                    .create_vertex_array()
                    .map_err(|e| format!("create vao: {e}"))?;
                let vbo = self
                    .gl
                    .create_buffer()
                    .map_err(|e| format!("create vbo: {e}"))?;
                let ebo = self
                    .gl
                    .create_buffer()
                    .map_err(|e| format!("create ebo: {e}"))?;

                self.gl.bind_vertex_array(Some(vao));
                self.gl.bind_buffer(glow::ARRAY_BUFFER, Some(vbo));
                self.gl.buffer_data_u8_slice(
                    glow::ARRAY_BUFFER,
                    bytemuck::cast_slice(&part.vertices),
                    glow::STATIC_DRAW,
                );

                self.gl.bind_buffer(glow::ELEMENT_ARRAY_BUFFER, Some(ebo));
                self.gl.buffer_data_u8_slice(
                    glow::ELEMENT_ARRAY_BUFFER,
                    bytemuck::cast_slice(&part.indices),
                    glow::STATIC_DRAW,
                );

                self.gl.enable_vertex_attrib_array(0);
                self.gl
                    .vertex_attrib_pointer_f32(0, 3, glow::FLOAT, false, stride, 0);
                self.gl.enable_vertex_attrib_array(1);
                self.gl
                    .vertex_attrib_pointer_f32(1, 3, glow::FLOAT, false, stride, 12);
                self.gl.enable_vertex_attrib_array(2);
                self.gl
                    .vertex_attrib_pointer_f32(2, 2, glow::FLOAT, false, stride, 24);
                self.gl.bind_vertex_array(None);

                self.parts.push(GpuPart {
                    vao,
                    vbo,
                    ebo,
                    index_count: part.indices.len() as i32,
                    entity_id: part.entity_id.clone(),
                    sub_part: part.sub_part.clone(),
                    level_id: part.level_id.clone(),
                    is_roof_or_ceiling: part.is_roof_or_ceiling,
                    is_wall: part.is_wall,
                    z_min_m: part.z_min_m,
                    z_max_m: part.z_max_m,
                    material: part.material.clone(),
                });
            }
        }
        Ok(())
    }

    fn upload_texture_rgba(
        &mut self,
        tex_id: &str,
        width: u32,
        height: u32,
        rgba: &[u8],
    ) -> Result<(), String> {
        let expected = (width as usize)
            .checked_mul(height as usize)
            .and_then(|px| px.checked_mul(4))
            .ok_or_else(|| "Texture dimensions overflow".to_string())?;
        if rgba.len() != expected {
            return Err(format!(
                "Texture '{tex_id}' size mismatch: got {} bytes, expected {expected}",
                rgba.len()
            ));
        }
        // SAFETY: Valid current GL context; old texture replaced and deleted if already present.
        unsafe {
            if let Some(old) = self.textures.remove(tex_id) {
                self.gl.delete_texture(old);
            }
            let tex = self
                .gl
                .create_texture()
                .map_err(|e| format!("create albedo texture: {e}"))?;
            self.gl.bind_texture(glow::TEXTURE_2D, Some(tex));
            self.gl.tex_image_2d(
                glow::TEXTURE_2D,
                0,
                glow::RGBA8 as i32,
                width.max(1) as i32,
                height.max(1) as i32,
                0,
                glow::RGBA,
                glow::UNSIGNED_BYTE,
                Some(rgba),
            );
            self.gl.generate_mipmap(glow::TEXTURE_2D);
            self.gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_MIN_FILTER,
                glow::LINEAR_MIPMAP_LINEAR as i32,
            );
            self.gl.tex_parameter_i32(
                glow::TEXTURE_2D,
                glow::TEXTURE_MAG_FILTER,
                glow::LINEAR as i32,
            );
            self.gl
                .tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_WRAP_S, glow::REPEAT as i32);
            self.gl
                .tex_parameter_i32(glow::TEXTURE_2D, glow::TEXTURE_WRAP_T, glow::REPEAT as i32);
            if self.max_anisotropy > 1.0 {
                self.gl.tex_parameter_f32(
                    glow::TEXTURE_2D,
                    glow::TEXTURE_MAX_ANISOTROPY_EXT,
                    self.max_anisotropy,
                );
            }
            self.gl.bind_texture(glow::TEXTURE_2D, None);
            self.textures.insert(tex_id.to_string(), tex);
        }
        Ok(())
    }

    fn clear_parts(&mut self) {
        self.point_lights.clear();
        // SAFETY: Current GL context owns all VAOs/VBOs/EBOs stored in `self.parts`.
        unsafe {
            self.gl.bind_vertex_array(None);
            for p in self.parts.drain(..) {
                self.gl.delete_vertex_array(p.vao);
                self.gl.delete_buffer(p.vbo);
                self.gl.delete_buffer(p.ebo);
            }
        }
    }

    fn destroy(mut self) {
        self.clear_parts();
        if let Some(post) = self.post.take() {
            post.destroy(&self.gl);
        }
        // SAFETY: Tearing down all GPU resources allocated in `init()` while GL context is current.
        unsafe {
            for (_id, tex) in self.textures.drain() {
                self.gl.delete_texture(tex);
            }
            self.gl.delete_vertex_array(self.sky_vao);
            self.gl.delete_vertex_array(self.ground_vao);
            self.gl.delete_buffer(self.ground_vbo);
            self.gl.delete_buffer(self.ground_ebo);
            self.gl.delete_framebuffer(self.shadow_fbo);
            self.gl.delete_texture(self.shadow_tex);
            self.gl.delete_program(self.shadow_prog);
            self.gl.delete_program(self.sky_prog);
            self.gl.delete_program(self.ground_prog);
            self.gl.delete_program(self.scene_prog);
            self.gl.delete_program(self.ssao_prog);
            self.gl.delete_program(self.ssao_blur_prog);
            self.gl.delete_program(self.bloom_extract_prog);
            self.gl.delete_program(self.bloom_blur_prog);
            self.gl.delete_program(self.composite_prog);
        }
    }
}

/// Pure-Rust OpenGL 3.3 renderer controller paired with a `Gtk.GLArea` viewport.
pub struct GlRenderer {
    viewport_width: u32,
    viewport_height: u32,
    last_entity_count: usize,
    gpu: Option<GlGpuState>,
    scene_mesh: Option<BuiltSceneMesh>,
    mesh_dirty: bool,
    /// Interactive orbit / walkthrough camera.
    pub camera: Camera3D,
    /// Active presentation style.
    pub render_style: RenderStyle,
    /// Real-time quality preset (`Performance`, `Standard`, or `Studio`).
    pub render_quality: RenderQuality,
    /// Live exposure compensation in photographic stops (`EV`, default `0.0`).
    pub exposure_ev: f32,
    /// Active filmic tone mapper (`"aces"`, `"agx"`, or `"reinhard"`).
    pub tone_mapper: String,
    /// Adjustable crease outline ink strength (`0.0..=1.0`, default `0.10` in Textured mode).
    pub crease_strength: f32,
    /// Interior artificial light intensity multiplier (`0.0..=4.0`, default `1.0`).
    pub interior_light_boost: f32,
    /// Daylight hour (`5.0..=22.0`) modulating sun position and sky ramp.
    pub time_of_day_hour: f32,
    /// Optional explicit compass `(azimuth_deg, elevation_deg)` overriding `time_of_day_hour`.
    pub sun_angles_override: Option<(f64, f64)>,
    /// Atmospheric turbidity (`1.7..=10.0`) passed to the Preetham ray-trace sky model.
    pub sky_turbidity: f32,
    /// Optional Dollhouse active level ID hiding stories above that level.
    pub dollhouse_level_id: Option<String>,
    /// Automatically hide roofs & ceilings when viewing from above or slicing levels.
    pub auto_hide_roofs: bool,
    /// Optional vertical or angled section cutting plane in Z-up world **meters**.
    pub section_plane: Option<SectionPlane>,
    /// Latest world AABB minimum `[x, y, z]` in meters.
    pub bounds_min: [f32; 3],
    /// Latest world AABB maximum `[x, y, z]` in meters.
    pub bounds_max: [f32; 3],
    /// Level bounds sorted ascending for Dollhouse filtering.
    pub levels: Vec<LevelBounds>,
    /// Sun/north orientation from SceneIR.
    pub sun: SunIR,
    /// Entity IDs currently highlighted as selected in the 3D viewport.
    pub selected_entity_ids: Vec<String>,
    /// Hovered entity ID under the pointer in 3D view.
    pub hovered_entity_id: Option<String>,
    /// Hovered sub-part label (used by Paint Brush face-only hover tinting).
    pub hovered_sub_part: Option<String>,
    /// When true, only highlight the hovered sub-part rather than the whole entity.
    pub hover_sub_part_only: bool,
    /// Active 60 FPS GPU transform preview override for dragged/rotated fixtures.
    pub transform_preview: Option<TransformPreview>,
    /// Enable multi-pass Screen-Space Ambient Occlusion & bilateral blur post-processing.
    pub ssao_enabled: bool,
    /// Render the shadow-receiving ground plane under the building (`default true`).
    pub ground_plane_enabled: bool,
    /// Enable GPU point lights extracted from emissive interior fixtures (`default true`).
    pub interior_lights_enabled: bool,
    /// Render architectural walls and roofs semi-transparently around opaque framing (`default false`).
    pub ghost_shell: bool,
    /// Queued RGBA8 image textures pending GPU upload keyed by logical `texture_id`.
    pending_textures: HashMap<String, TexturePayload>,
    /// Retained texture registry for re-upload if GL context re-realizes.
    registered_textures: HashMap<String, TexturePayload>,
}

impl Default for GlRenderer {
    fn default() -> Self {
        Self::new(1, 1)
    }
}

impl GlRenderer {
    /// Construct a new uninitialized renderer with fallback dimensions `(w, h)`.
    pub fn new(viewport_width: u32, viewport_height: u32) -> Self {
        Self {
            viewport_width: viewport_width.max(1),
            viewport_height: viewport_height.max(1),
            last_entity_count: 0,
            gpu: None,
            scene_mesh: None,
            mesh_dirty: false,
            camera: Camera3D::default(),
            render_style: RenderStyle::Textured,
            render_quality: RenderQuality::Studio,
            exposure_ev: 0.0,
            tone_mapper: "aces".to_string(),
            crease_strength: 0.10,
            interior_light_boost: 1.0,
            time_of_day_hour: 13.5,
            sun_angles_override: None,
            sky_turbidity: 2.5,
            dollhouse_level_id: None,
            auto_hide_roofs: true,
            section_plane: None,
            bounds_min: [-4.0, -4.0, 0.0],
            bounds_max: [4.0, 4.0, 3.5],
            levels: Vec::new(),
            sun: SunIR::default(),
            selected_entity_ids: Vec::new(),
            hovered_entity_id: None,
            hovered_sub_part: None,
            hover_sub_part_only: false,
            transform_preview: None,
            ssao_enabled: true,
            ground_plane_enabled: true,
            interior_lights_enabled: true,
            ghost_shell: false,
            pending_textures: HashMap::new(),
            registered_textures: HashMap::new(),
        }
    }

    /// Register an RGBA8 surface texture for materials referencing `tex_id`.
    pub fn register_texture_rgba(
        &mut self,
        tex_id: String,
        width: u32,
        height: u32,
        rgba: Vec<u8>,
    ) -> Result<(), String> {
        let expected = (width as usize)
            .checked_mul(height as usize)
            .and_then(|px| px.checked_mul(4))
            .ok_or_else(|| "Texture dimensions overflow".to_string())?;
        if width == 0 || height == 0 || rgba.len() != expected {
            return Err(format!(
                "Invalid RGBA texture '{tex_id}': {width}x{height}, len={}",
                rgba.len()
            ));
        }
        self.registered_textures
            .insert(tex_id.clone(), (width, height, rgba.clone()));
        self.pending_textures.insert(tex_id, (width, height, rgba));
        Ok(())
    }

    /// Read-only access to registered RGBA8 textures `(width, height, rgba_bytes)`.
    pub fn registered_textures(&self) -> &HashMap<String, (u32, u32, Vec<u8>)> {
        &self.registered_textures
    }

    /// Render the current scene headlessly via EGL to tightly packed RGBA8 pixels.
    pub fn render_offscreen_rgba(
        &mut self,
        width: u32,
        height: u32,
    ) -> Result<OffscreenImage, String> {
        render_offscreen(self, width, height)
    }

    /// Render the current scene on CPU without an OpenGL context to straight RGBA8 pixels.
    pub fn render_software_rgba(
        &self,
        width: u32,
        height: u32,
        shadows: bool,
    ) -> Result<OffscreenImage, String> {
        render_software(self, width, height, shadows)
    }

    /// Update viewport framebuffer dimensions in physical pixels.
    pub fn resize(&mut self, width: u32, height: u32) {
        self.viewport_width = width.max(1);
        self.viewport_height = height.max(1);
    }

    /// Record summary entity count metadata.
    pub fn sync_summary(&mut self, summary: &SceneSummary) {
        self.last_entity_count = summary.total_entities;
    }

    /// Queue a newly compiled [`BuiltSceneMesh`] for GPU upload on the next render frame.
    pub fn set_scene_mesh(&mut self, mesh: BuiltSceneMesh, sun: SunIR, auto_fit: bool) {
        self.bounds_min = mesh.bounds_min;
        self.bounds_max = mesh.bounds_max;
        self.levels = mesh.levels.clone();
        self.sun = sun;
        if auto_fit {
            self.camera.fit_bounds(self.bounds_min, self.bounds_max);
        }
        self.scene_mesh = Some(mesh);
        self.mesh_dirty = true;
    }

    /// Initialize OpenGL 3.3 Core shaders and shadow buffers inside active GL context.
    pub fn init_gl(&mut self) -> Result<(), String> {
        if let Some(old) = self.gpu.take() {
            old.destroy();
        }
        let mut gpu = GlGpuState::init()?;
        if let Some(ref mesh) = self.scene_mesh {
            gpu.upload_mesh(mesh)?;
        }
        self.mesh_dirty = false;
        self.gpu = Some(gpu);
        Ok(())
    }

    /// Release all GPU objects cleanly before destroying the OpenGL context.
    pub fn destroy_gl(&mut self) {
        if let Some(gpu) = self.gpu.take() {
            gpu.destroy();
        }
    }

    /// Reframe camera smoothly around the current scene bounding box.
    pub fn fit_scene(&mut self) {
        self.camera.fit_bounds(self.bounds_min, self.bounds_max);
    }

    /// Apply a standard architectural camera angle preset.
    pub fn set_camera_preset(&mut self, preset: CameraPreset) {
        self.camera
            .set_preset(preset, self.bounds_min, self.bounds_max);
    }

    /// Return current renderer status without requiring an active GL context.
    pub fn status(&self) -> RendererStatus {
        RendererStatus {
            backend: concat!("glow-", env!("CARGO_PKG_VERSION")),
            viewport_width: self.viewport_width,
            viewport_height: self.viewport_height,
            entity_count: self.last_entity_count,
            gl_initialized: self.gpu.is_some(),
        }
    }

    /// Compute normalized sun direction vector `[x, y, z]` toward sun from compass override or
    /// north angle + local time of day.
    pub fn active_sun_direction(&self) -> Vec3 {
        if let Some((azimuth_deg, elevation_deg)) = self.sun_angles_override {
            return sun_direction_from_compass(
                self.sun.north_angle_deg,
                azimuth_deg,
                elevation_deg,
            );
        }
        sun_direction_from_time(self.sun.north_angle_deg, self.time_of_day_hour)
    }

    /// Compute active viewport aspect ratio (`width / height`).
    pub fn aspect_ratio(&self) -> f32 {
        (self.viewport_width as f32) / (self.viewport_height.max(1) as f32)
    }

    /// Unproject OpenGL NDC coordinates `(ndc_x, ndc_y)` into `(origin_m, dir_m)`.
    pub fn screen_ray(&self, ndc_x: f32, ndc_y: f32) -> (Vec3, Vec3) {
        self.camera.screen_ray(ndc_x, ndc_y, self.aspect_ratio())
    }

    /// Project a world-space point `pos_m` (Z-up meters) into OpenGL NDC `[x, y, z]`.
    ///
    /// Returns `None` when the point lies behind the camera plane (`clip.w <= 1e-4`).
    pub fn project_world_point(&self, pos_m: [f32; 3]) -> Option<[f32; 3]> {
        let vp = self.camera.proj_matrix(self.aspect_ratio()) * self.camera.view_matrix();
        let clip = vp * Vec3::from_array(pos_m).extend(1.0);
        if !clip.w.is_finite() || clip.w <= 1e-4 {
            return None;
        }
        let inv_w = 1.0 / clip.w;
        Some([clip.x * inv_w, clip.y * inv_w, clip.z * inv_w])
    }

    /// Apply a zero-rebuild GPU model matrix offset for smooth 60 FPS interactive drags.
    pub fn set_transform_preview(
        &mut self,
        entity_id: String,
        pivot_m: [f32; 3],
        delta_pos_m: [f32; 3],
        delta_rot_z_rad: f32,
    ) {
        self.transform_preview = Some(TransformPreview {
            entity_id,
            pivot_m: Vec3::from_array(pivot_m),
            delta_pos_m: Vec3::from_array(delta_pos_m),
            delta_rot_z_rad,
        });
    }

    /// Build the active visibility filter matching Dollhouse & Auto-Hide Roofs state.
    pub fn active_pick_filter(&self) -> PickFilter {
        let hide_roofs = self.camera.mode != CameraMode::Walkthrough
            && self.auto_hide_roofs
            && (self.camera.is_looking_down() || self.dollhouse_level_id.is_some());
        let level_cutoff_z_m = self.dollhouse_level_id.as_ref().and_then(|id| {
            self.levels
                .iter()
                .find(|lvl| lvl.id == *id)
                .map(|lvl| lvl.top_z_m)
        });
        PickFilter {
            hide_roofs,
            dollhouse_level_id: self.dollhouse_level_id.clone(),
            level_cutoff_z_m,
            section_plane: self.section_plane,
        }
    }

    fn part_visible(&self, part: &GpuPart, filter: &PickFilter) -> bool {
        is_part_visible(
            &part.level_id,
            part.is_roof_or_ceiling,
            part.z_min_m,
            part.z_max_m,
            filter,
        )
    }

    pub(crate) fn part_model_matrix(&self, entity_id: &str) -> Mat4 {
        if let Some(ref preview) = self.transform_preview {
            if preview.entity_id == entity_id {
                return preview.model_matrix();
            }
        }
        Mat4::IDENTITY
    }

    pub(crate) fn part_highlight_mode_ids(&self, entity_id: &str, sub_part: &str) -> i32 {
        if self.selected_entity_ids.iter().any(|id| id == entity_id) {
            return 2;
        }
        if self.hovered_entity_id.as_deref() == Some(entity_id)
            && (!self.hover_sub_part_only || self.hovered_sub_part.as_deref() == Some(sub_part))
        {
            return 1;
        }
        0
    }

    fn part_highlight_mode(&self, part: &GpuPart) -> i32 {
        self.part_highlight_mode_ids(&part.entity_id, &part.sub_part)
    }

    /// Return dusk/night factor in `[0.0, 1.0]` (`0.0` midday -> `1.0` twilight/night).
    pub fn effective_dusk_factor(&self) -> f32 {
        let sz = self.active_sun_direction().z;
        let t = ((0.28 - sz) / (0.28 - 0.02)).clamp(0.0, 1.0);
        t * t * (3.0 - 2.0 * t)
    }

    /// Return tone mapper shader index (`0=aces`, `1=agx`, `2=reinhard`).
    pub fn tone_mapper_index(&self) -> i32 {
        match self.tone_mapper.trim().to_lowercase().as_str() {
            "agx" => 1,
            "reinhard" => 2,
            _ => 0,
        }
    }

    /// Render shadow pass, backdrop, opaque geometry, and transparent glass into `Gtk.GLArea` FBO.
    pub fn render_gl(&mut self) -> Result<(), String> {
        let Some(mut gpu) = self.gpu.take() else {
            return Err("OpenGL renderer not initialized (call init_gl first)".to_string());
        };
        if self.mesh_dirty {
            if let Some(ref mesh) = self.scene_mesh {
                if let Err(err) = gpu.upload_mesh(mesh) {
                    self.gpu = Some(gpu);
                    return Err(err);
                }
            }
            self.mesh_dirty = false;
        }
        // On-demand GPU texture upload: upload only textures referenced by active geometry
        // (plus ground plane when enabled) or updates to already-resident GPU textures.
        let needed_ids = collect_needed_texture_ids(&gpu.parts, self.ground_plane_enabled);
        let pending: Vec<(String, TexturePayload)> = self.pending_textures.drain().collect();
        for (tex_id, (w, h, rgba)) in pending {
            if needed_ids.contains(&tex_id) || gpu.textures.contains_key(&tex_id) {
                if let Err(err) = gpu.upload_texture_rgba(&tex_id, w, h, &rgba) {
                    self.gpu = Some(gpu);
                    return Err(err);
                }
            }
        }
        for tex_id in &needed_ids {
            if gpu.textures.contains_key(tex_id) {
                continue;
            }
            if let Some((w, h, rgba)) = self.registered_textures.get(tex_id) {
                if let Err(err) = gpu.upload_texture_rgba(tex_id, *w, *h, rgba) {
                    self.gpu = Some(gpu);
                    return Err(err);
                }
            }
        }

        let sun_dir = self.active_sun_direction();
        let light_vp = compute_light_vp(self.bounds_min, self.bounds_max, sun_dir);
        let aspect = self.aspect_ratio();
        let view = self.camera.view_matrix();
        let proj = self.camera.proj_matrix(aspect);
        let vp = proj * view;
        let inv_vp = vp.inverse();
        let cam_pos = self.camera.eye_pos();

        let filter = self.active_pick_filter();
        let style_int = self.render_style as i32;

        // SAFETY: Valid current Gtk.GLArea OpenGL context; restore caller's DRAW_FRAMEBUFFER before
        // drawing final composited image so GTK4 or offscreen FBO readback works reliably.
        let need_rebuild_post = match gpu.post.as_ref() {
            Some(p) => p.width != self.viewport_width || p.height != self.viewport_height,
            None => true,
        };
        if need_rebuild_post {
            if let Some(old_post) = gpu.post.take() {
                old_post.destroy(&gpu.gl);
            }
            match PostTargets::create(&gpu.gl, self.viewport_width, self.viewport_height) {
                Ok(p) => gpu.post = Some(p),
                Err(err) => {
                    self.gpu = Some(gpu);
                    return Err(err);
                }
            }
        }
        let Some(ref post) = gpu.post else {
            self.gpu = Some(gpu);
            return Err("Post-processing targets missing".to_string());
        };

        let vp_w = self.viewport_width as i32;
        let vp_h = self.viewport_height as i32;
        let half_w = (self.viewport_width / 2).max(1) as i32;
        let half_h = (self.viewport_height / 2).max(1) as i32;

        unsafe {
            let gl = &gpu.gl;
            let raw_prev_fbo = gl.get_parameter_i32(glow::DRAW_FRAMEBUFFER_BINDING) as u32;
            let target_fbo = NonZeroU32::new(raw_prev_fbo).map(glow::NativeFramebuffer);

            // 1. Directional sun shadow pass
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(gpu.shadow_fbo));
            gl.viewport(0, 0, SHADOW_MAP_SIZE, SHADOW_MAP_SIZE);
            gl.enable(glow::DEPTH_TEST);
            gl.depth_mask(true);
            gl.disable(glow::BLEND);
            gl.clear(glow::DEPTH_BUFFER_BIT);
            gl.use_program(Some(gpu.shadow_prog));
            set_uniform_mat4(gl, gpu.shadow_prog, "u_light_vp", &light_vp);
            let (sec_enabled, sec_plane) = match self.section_plane {
                Some(p) if p.enabled => (1, [p.normal[0], p.normal[1], p.normal[2], p.offset_m]),
                _ => (0, [1.0, 0.0, 0.0, 0.0]),
            };
            if let Some(loc) = gl.get_uniform_location(gpu.shadow_prog, "u_section_enabled") {
                gl.uniform_1_i32(Some(&loc), sec_enabled);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.shadow_prog, "u_section_plane") {
                gl.uniform_4_f32(
                    Some(&loc),
                    sec_plane[0],
                    sec_plane[1],
                    sec_plane[2],
                    sec_plane[3],
                );
            }
            for part in &gpu.parts {
                let is_ghost_shadow_skip =
                    self.ghost_shell && (part.is_wall || part.is_roof_or_ceiling);
                if part.material.transparent
                    || is_ghost_shadow_skip
                    || !self.part_visible(part, &filter)
                {
                    continue;
                }
                let model_mat = self.part_model_matrix(&part.entity_id);
                set_uniform_mat4(gl, gpu.shadow_prog, "u_model", &model_mat);
                gl.bind_vertex_array(Some(part.vao));
                gl.draw_elements(glow::TRIANGLES, part.index_count, glow::UNSIGNED_INT, 0);
            }

            // 2. MRT offscreen scene pass (Color + World Normal + Depth)
            gl.bind_framebuffer(glow::FRAMEBUFFER, Some(post.scene_fbo));
            gl.draw_buffers(&[glow::COLOR_ATTACHMENT0, glow::COLOR_ATTACHMENT1]);
            gl.viewport(0, 0, vp_w, vp_h);
            gl.clear_color(0.89, 0.91, 0.93, 1.0);
            gl.clear(glow::COLOR_BUFFER_BIT | glow::DEPTH_BUFFER_BIT);

            // 3. Sky & procedural architectural horizon backdrop
            gl.depth_mask(false);
            gl.disable(glow::DEPTH_TEST);
            gl.disable(glow::CULL_FACE);
            gl.use_program(Some(gpu.sky_prog));
            set_uniform_mat4(gl, gpu.sky_prog, "u_inv_vp", &inv_vp);
            if let Some(loc) = gl.get_uniform_location(gpu.sky_prog, "u_cam_pos") {
                gl.uniform_3_f32(Some(&loc), cam_pos.x, cam_pos.y, cam_pos.z);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.sky_prog, "u_sun_dir") {
                gl.uniform_3_f32(Some(&loc), sun_dir.x, sun_dir.y, sun_dir.z);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.sky_prog, "u_render_style") {
                gl.uniform_1_i32(Some(&loc), style_int);
            }
            let dusk = self.effective_dusk_factor();
            let quality_tier = self.render_quality as i32;
            let eff_ssao = self.ssao_enabled && self.render_quality != RenderQuality::Performance;
            let eff_bloom = self.render_quality == RenderQuality::Studio
                && self.render_style == RenderStyle::Textured;
            let eff_light_boost = self.interior_light_boost.clamp(0.0, 4.0) * (1.0 + 1.4 * dusk);
            if let Some(loc) = gl.get_uniform_location(gpu.sky_prog, "u_dusk_factor") {
                gl.uniform_1_f32(Some(&loc), dusk);
            }
            gl.bind_vertex_array(Some(gpu.sky_vao));
            gl.draw_arrays(glow::TRIANGLES, 0, 3);

            // 4. Opaque ground plane + stylized PBR pass
            gl.enable(glow::DEPTH_TEST);
            gl.depth_mask(true);
            let ground_z_m = self.bounds_min[2] - 0.002;
            if self.ground_plane_enabled && cam_pos.z >= ground_z_m {
                gl.enable(glow::POLYGON_OFFSET_FILL);
                gl.polygon_offset(1.0, 1.0);
                gl.use_program(Some(gpu.ground_prog));
                set_uniform_mat4(gl, gpu.ground_prog, "u_vp", &vp);
                set_uniform_mat4(gl, gpu.ground_prog, "u_light_vp", &light_vp);
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_ground_origin") {
                    gl.uniform_3_f32(Some(&loc), cam_pos.x, cam_pos.y, ground_z_m);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_ground_half_extent")
                {
                    gl.uniform_1_f32(Some(&loc), 220.0);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_cam_pos") {
                    gl.uniform_3_f32(Some(&loc), cam_pos.x, cam_pos.y, cam_pos.z);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_sun_dir") {
                    gl.uniform_3_f32(Some(&loc), sun_dir.x, sun_dir.y, sun_dir.z);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_render_style") {
                    gl.uniform_1_i32(Some(&loc), style_int);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_quality_tier") {
                    gl.uniform_1_i32(Some(&loc), quality_tier);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_dusk_factor") {
                    gl.uniform_1_f32(Some(&loc), dusk);
                }
                gl.active_texture(glow::TEXTURE0);
                gl.bind_texture(glow::TEXTURE_2D, Some(gpu.shadow_tex));
                if let Some(loc) = gl.get_uniform_location(gpu.ground_prog, "u_shadow_map") {
                    gl.uniform_1_i32(Some(&loc), 0);
                }
                bind_optional_tex(
                    gl,
                    gpu.ground_prog,
                    glow::TEXTURE1,
                    1,
                    "u_albedo_tex",
                    "u_has_albedo_tex",
                    gpu.textures.get("builtin/grass/albedo").copied(),
                );
                bind_optional_tex(
                    gl,
                    gpu.ground_prog,
                    glow::TEXTURE2,
                    2,
                    "u_normal_tex",
                    "u_has_normal_tex",
                    gpu.textures.get("builtin/grass/normal").copied(),
                );
                bind_optional_tex(
                    gl,
                    gpu.ground_prog,
                    glow::TEXTURE3,
                    3,
                    "u_roughness_tex",
                    "u_has_roughness_tex",
                    gpu.textures.get("builtin/grass/roughness").copied(),
                );
                gl.bind_vertex_array(Some(gpu.ground_vao));
                gl.draw_elements(glow::TRIANGLES, 6, glow::UNSIGNED_INT, 0);
                gl.disable(glow::POLYGON_OFFSET_FILL);
            }

            gl.use_program(Some(gpu.scene_prog));
            set_uniform_mat4(gl, gpu.scene_prog, "u_vp", &vp);
            set_uniform_mat4(gl, gpu.scene_prog, "u_light_vp", &light_vp);
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_cam_pos") {
                gl.uniform_3_f32(Some(&loc), cam_pos.x, cam_pos.y, cam_pos.z);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_sun_dir") {
                gl.uniform_3_f32(Some(&loc), sun_dir.x, sun_dir.y, sun_dir.z);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_render_style") {
                gl.uniform_1_i32(Some(&loc), style_int);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_quality_tier") {
                gl.uniform_1_i32(Some(&loc), quality_tier);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_dusk_factor") {
                gl.uniform_1_f32(Some(&loc), dusk);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_section_enabled") {
                gl.uniform_1_i32(Some(&loc), sec_enabled);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_section_plane") {
                gl.uniform_4_f32(
                    Some(&loc),
                    sec_plane[0],
                    sec_plane[1],
                    sec_plane[2],
                    sec_plane[3],
                );
            }
            upload_point_lights(
                gl,
                gpu.scene_prog,
                &gpu.point_lights,
                &filter,
                cam_pos,
                self.interior_lights_enabled,
                eff_light_boost,
            );
            gl.active_texture(glow::TEXTURE0);
            gl.bind_texture(glow::TEXTURE_2D, Some(gpu.shadow_tex));
            if let Some(loc) = gl.get_uniform_location(gpu.scene_prog, "u_shadow_map") {
                gl.uniform_1_i32(Some(&loc), 0);
            }

            let is_xray = self.render_style == RenderStyle::XRay;
            let is_ghost_shell = self.ghost_shell;
            for part in &gpu.parts {
                if !self.part_visible(part, &filter) {
                    continue;
                }
                let is_ghost = (is_xray && part.is_wall)
                    || (is_ghost_shell && (part.is_wall || part.is_roof_or_ceiling));
                let is_trans = part.material.transparent
                    || part.material.style == MaterialStyle::Glass
                    || is_ghost;
                if is_trans {
                    continue;
                }
                let model_mat = self.part_model_matrix(&part.entity_id);
                let hl_mode = self.part_highlight_mode(part);
                draw_gpu_part(
                    gl,
                    gpu.scene_prog,
                    part,
                    1.0,
                    &model_mat,
                    hl_mode,
                    &gpu.textures,
                );
            }

            // 5. Transparent glass & X-Ray walls pass (write color only, preserve opaque normals)
            gl.draw_buffers(&[glow::COLOR_ATTACHMENT0]);
            gl.enable(glow::BLEND);
            gl.blend_func(glow::SRC_ALPHA, glow::ONE_MINUS_SRC_ALPHA);
            gl.depth_mask(false);
            for part in &gpu.parts {
                if !self.part_visible(part, &filter) {
                    continue;
                }
                let is_ghost = (is_xray && part.is_wall)
                    || (is_ghost_shell && (part.is_wall || part.is_roof_or_ceiling));
                let is_glass =
                    part.material.transparent || part.material.style == MaterialStyle::Glass;
                if !is_ghost && !is_glass {
                    continue;
                }
                let alpha_ovr = if is_ghost_shell && (part.is_wall || part.is_roof_or_ceiling) {
                    0.22
                } else if is_xray && part.is_wall {
                    0.25
                } else {
                    1.0
                };
                let model_mat = self.part_model_matrix(&part.entity_id);
                let hl_mode = self.part_highlight_mode(part);
                draw_gpu_part(
                    gl,
                    gpu.scene_prog,
                    part,
                    alpha_ovr,
                    &model_mat,
                    hl_mode,
                    &gpu.textures,
                );
            }
            gl.disable(glow::BLEND);
            gl.disable(glow::DEPTH_TEST);

            // 6. Half-resolution SSAO + Depth-aware bilateral blur
            if eff_ssao {
                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(post.ssao_fbo));
                gl.viewport(0, 0, half_w, half_h);
                gl.use_program(Some(gpu.ssao_prog));
                gl.active_texture(glow::TEXTURE0);
                gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_depth_tex));
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_prog, "u_depth_tex") {
                    gl.uniform_1_i32(Some(&loc), 0);
                }
                gl.active_texture(glow::TEXTURE1);
                gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_normal_tex));
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_prog, "u_normal_tex") {
                    gl.uniform_1_i32(Some(&loc), 1);
                }
                set_uniform_mat4(gl, gpu.ssao_prog, "u_vp", &vp);
                set_uniform_mat4(gl, gpu.ssao_prog, "u_inv_vp", &inv_vp);
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_prog, "u_cam_pos") {
                    gl.uniform_3_f32(Some(&loc), cam_pos.x, cam_pos.y, cam_pos.z);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_prog, "u_radius_m") {
                    gl.uniform_1_f32(Some(&loc), 0.55);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_prog, "u_bias_m") {
                    gl.uniform_1_f32(Some(&loc), 0.025);
                }
                gl.bind_vertex_array(Some(gpu.sky_vao));
                gl.draw_arrays(glow::TRIANGLES, 0, 3);

                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(post.ssao_blur_fbo));
                gl.use_program(Some(gpu.ssao_blur_prog));
                gl.active_texture(glow::TEXTURE0);
                gl.bind_texture(glow::TEXTURE_2D, Some(post.ssao_tex));
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_blur_prog, "u_ssao_tex") {
                    gl.uniform_1_i32(Some(&loc), 0);
                }
                gl.active_texture(glow::TEXTURE1);
                gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_depth_tex));
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_blur_prog, "u_depth_tex") {
                    gl.uniform_1_i32(Some(&loc), 1);
                }
                if let Some(loc) = gl.get_uniform_location(gpu.ssao_blur_prog, "u_texel_size") {
                    gl.uniform_2_f32(Some(&loc), 1.0 / (half_w as f32), 1.0 / (half_h as f32));
                }
                gl.draw_arrays(glow::TRIANGLES, 0, 3);
            }

            // 6b. Half-resolution HDR emissive bloom (extract + 2-pass separable Gaussian blur)
            if eff_bloom {
                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(post.bloom_fbo_a));
                gl.viewport(0, 0, half_w, half_h);
                gl.use_program(Some(gpu.bloom_extract_prog));
                gl.active_texture(glow::TEXTURE0);
                gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_color_tex));
                if let Some(loc) = gl.get_uniform_location(gpu.bloom_extract_prog, "u_color_tex") {
                    gl.uniform_1_i32(Some(&loc), 0);
                }
                gl.bind_vertex_array(Some(gpu.sky_vao));
                gl.draw_arrays(glow::TRIANGLES, 0, 3);

                gl.use_program(Some(gpu.bloom_blur_prog));
                if let Some(loc) = gl.get_uniform_location(gpu.bloom_blur_prog, "u_texel_size") {
                    gl.uniform_2_f32(Some(&loc), 1.0 / (half_w as f32), 1.0 / (half_h as f32));
                }
                if let Some(loc) = gl.get_uniform_location(gpu.bloom_blur_prog, "u_tex") {
                    gl.uniform_1_i32(Some(&loc), 0);
                }
                // Horizontal blur: A -> B
                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(post.bloom_fbo_b));
                gl.bind_texture(glow::TEXTURE_2D, Some(post.bloom_tex_a));
                if let Some(loc) = gl.get_uniform_location(gpu.bloom_blur_prog, "u_dir") {
                    gl.uniform_2_f32(Some(&loc), 1.0, 0.0);
                }
                gl.draw_arrays(glow::TRIANGLES, 0, 3);
                // Vertical blur: B -> A
                gl.bind_framebuffer(glow::FRAMEBUFFER, Some(post.bloom_fbo_a));
                gl.bind_texture(glow::TEXTURE_2D, Some(post.bloom_tex_b));
                if let Some(loc) = gl.get_uniform_location(gpu.bloom_blur_prog, "u_dir") {
                    gl.uniform_2_f32(Some(&loc), 0.0, 1.0);
                }
                gl.draw_arrays(glow::TRIANGLES, 0, 3);
            }

            // 7. Composite SSAO + bloom + crease outlines + ACES/AgX + FXAA into caller's FBO
            gl.bind_framebuffer(glow::FRAMEBUFFER, target_fbo);
            gl.viewport(0, 0, vp_w, vp_h);
            gl.use_program(Some(gpu.composite_prog));
            gl.active_texture(glow::TEXTURE0);
            gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_color_tex));
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_color_tex") {
                gl.uniform_1_i32(Some(&loc), 0);
            }
            gl.active_texture(glow::TEXTURE1);
            gl.bind_texture(glow::TEXTURE_2D, Some(post.ssao_blur_tex));
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_ssao_tex") {
                gl.uniform_1_i32(Some(&loc), 1);
            }
            gl.active_texture(glow::TEXTURE2);
            gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_normal_tex));
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_normal_tex") {
                gl.uniform_1_i32(Some(&loc), 2);
            }
            gl.active_texture(glow::TEXTURE3);
            gl.bind_texture(glow::TEXTURE_2D, Some(post.scene_depth_tex));
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_depth_tex") {
                gl.uniform_1_i32(Some(&loc), 3);
            }
            gl.active_texture(glow::TEXTURE4);
            gl.bind_texture(glow::TEXTURE_2D, Some(post.bloom_tex_a));
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_bloom_tex") {
                gl.uniform_1_i32(Some(&loc), 4);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_texel_size") {
                gl.uniform_2_f32(Some(&loc), 1.0 / (vp_w as f32), 1.0 / (vp_h as f32));
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_render_style") {
                gl.uniform_1_i32(Some(&loc), style_int);
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_ssao_enabled") {
                gl.uniform_1_i32(Some(&loc), i32::from(eff_ssao));
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_bloom_enabled") {
                gl.uniform_1_i32(Some(&loc), i32::from(eff_bloom));
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_exposure_ev") {
                gl.uniform_1_f32(Some(&loc), self.exposure_ev.clamp(-4.0, 4.0));
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_tone_mapper") {
                gl.uniform_1_i32(Some(&loc), self.tone_mapper_index());
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_crease_strength") {
                gl.uniform_1_f32(Some(&loc), self.crease_strength.clamp(0.0, 1.0));
            }
            if let Some(loc) = gl.get_uniform_location(gpu.composite_prog, "u_fxaa_enabled") {
                gl.uniform_1_i32(Some(&loc), 1);
            }
            gl.bind_vertex_array(Some(gpu.sky_vao));
            gl.draw_arrays(glow::TRIANGLES, 0, 3);

            gl.active_texture(glow::TEXTURE0);
            gl.bind_texture(glow::TEXTURE_2D, None);
            gl.depth_mask(true);
            gl.enable(glow::DEPTH_TEST);
            gl.bind_vertex_array(None);
            gl.use_program(None);
        }

        self.gpu = Some(gpu);
        Ok(())
    }
}

unsafe fn bind_optional_tex(
    gl: &glow::Context,
    prog: glow::Program,
    unit: u32,
    unit_idx: i32,
    sampler_name: &str,
    flag_name: &str,
    handle: Option<glow::Texture>,
) {
    if let Some(tex) = handle {
        gl.active_texture(unit);
        gl.bind_texture(glow::TEXTURE_2D, Some(tex));
        if let Some(loc) = gl.get_uniform_location(prog, sampler_name) {
            gl.uniform_1_i32(Some(&loc), unit_idx);
        }
        if let Some(loc) = gl.get_uniform_location(prog, flag_name) {
            gl.uniform_1_i32(Some(&loc), 1);
        }
    } else if let Some(loc) = gl.get_uniform_location(prog, flag_name) {
        gl.uniform_1_i32(Some(&loc), 0);
    }
}

unsafe fn draw_gpu_part(
    gl: &glow::Context,
    prog: glow::Program,
    part: &GpuPart,
    alpha_ovr: f32,
    model_mat: &Mat4,
    highlight_mode: i32,
    textures: &HashMap<String, glow::Texture>,
) {
    set_uniform_mat4(gl, prog, "u_model", model_mat);
    if let Some(loc) = gl.get_uniform_location(prog, "u_highlight_mode") {
        gl.uniform_1_i32(Some(&loc), highlight_mode);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_base_color") {
        let c = part.material.base_color;
        gl.uniform_4_f32(Some(&loc), c[0], c[1], c[2], c[3]);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_emission") {
        let em = part.material.emission;
        gl.uniform_3_f32(Some(&loc), em[0], em[1], em[2]);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_roughness") {
        gl.uniform_1_f32(Some(&loc), part.material.roughness);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_metallic") {
        gl.uniform_1_f32(Some(&loc), part.material.metallic);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_mat_style") {
        gl.uniform_1_i32(Some(&loc), part.material.style as i32);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_pattern_scale") {
        gl.uniform_1_f32(Some(&loc), part.material.pattern_scale);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_pattern_rot_deg") {
        gl.uniform_1_f32(Some(&loc), part.material.pattern_rotation_deg);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_alpha_override") {
        gl.uniform_1_f32(Some(&loc), alpha_ovr);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_tint_albedo_tex") {
        gl.uniform_1_i32(
            Some(&loc),
            i32::from(part.material.albedo_texture_is_tinted),
        );
    }
    let tex_handle = part
        .material
        .albedo_texture
        .as_deref()
        .and_then(|id| textures.get(id).copied());
    if let Some(tex) = tex_handle {
        gl.active_texture(glow::TEXTURE1);
        gl.bind_texture(glow::TEXTURE_2D, Some(tex));
        if let Some(loc) = gl.get_uniform_location(prog, "u_albedo_tex") {
            gl.uniform_1_i32(Some(&loc), 1);
        }
        if let Some(loc) = gl.get_uniform_location(prog, "u_has_albedo_tex") {
            gl.uniform_1_i32(Some(&loc), 1);
        }
    } else if let Some(loc) = gl.get_uniform_location(prog, "u_has_albedo_tex") {
        gl.uniform_1_i32(Some(&loc), 0);
    }
    let norm_handle = part
        .material
        .normal_texture
        .as_deref()
        .and_then(|id| textures.get(id).copied());
    if let Some(tex) = norm_handle {
        gl.active_texture(glow::TEXTURE2);
        gl.bind_texture(glow::TEXTURE_2D, Some(tex));
        if let Some(loc) = gl.get_uniform_location(prog, "u_normal_tex") {
            gl.uniform_1_i32(Some(&loc), 2);
        }
        if let Some(loc) = gl.get_uniform_location(prog, "u_has_normal_tex") {
            gl.uniform_1_i32(Some(&loc), 1);
        }
    } else if let Some(loc) = gl.get_uniform_location(prog, "u_has_normal_tex") {
        gl.uniform_1_i32(Some(&loc), 0);
    }
    let rough_handle = part
        .material
        .roughness_texture
        .as_deref()
        .and_then(|id| textures.get(id).copied());
    if let Some(tex) = rough_handle {
        gl.active_texture(glow::TEXTURE3);
        gl.bind_texture(glow::TEXTURE_2D, Some(tex));
        if let Some(loc) = gl.get_uniform_location(prog, "u_roughness_tex") {
            gl.uniform_1_i32(Some(&loc), 3);
        }
        if let Some(loc) = gl.get_uniform_location(prog, "u_has_roughness_tex") {
            gl.uniform_1_i32(Some(&loc), 1);
        }
    } else if let Some(loc) = gl.get_uniform_location(prog, "u_has_roughness_tex") {
        gl.uniform_1_i32(Some(&loc), 0);
    }
    gl.bind_vertex_array(Some(part.vao));
    gl.draw_elements(glow::TRIANGLES, part.index_count, glow::UNSIGNED_INT, 0);
}

unsafe fn set_uniform_mat4(gl: &glow::Context, prog: glow::Program, name: &str, mat: &Mat4) {
    if let Some(loc) = gl.get_uniform_location(prog, name) {
        gl.uniform_matrix_4_f32_slice(Some(&loc), false, &mat.to_cols_array());
    }
}

pub(crate) fn extract_point_lights(mesh: &BuiltSceneMesh) -> Vec<GpuPointLight> {
    estisketch_3d_core::extract_point_lights(mesh)
        .into_iter()
        .map(|l| GpuPointLight {
            level_id: l.level_id,
            is_roof_or_ceiling: l.is_roof_or_ceiling,
            z_min_m: l.z_min_m,
            z_max_m: l.z_max_m,
            pos: Vec3::from_array(l.pos),
            color: Vec3::from_array(l.tint) * l.gl_intensity,
            range_m: l.range_m,
        })
        .collect()
}

unsafe fn upload_point_lights(
    gl: &glow::Context,
    prog: glow::Program,
    lights: &[GpuPointLight],
    filter: &PickFilter,
    cam_pos: Vec3,
    enabled: bool,
    boost: f32,
) {
    if !enabled || lights.is_empty() {
        if let Some(loc) = gl.get_uniform_location(prog, "u_num_point_lights") {
            gl.uniform_1_i32(Some(&loc), 0);
        }
        return;
    }

    let mut visible: Vec<&GpuPointLight> = lights
        .iter()
        .filter(|l| {
            is_part_visible(
                &l.level_id,
                l.is_roof_or_ceiling,
                l.z_min_m,
                l.z_max_m,
                filter,
            )
        })
        .collect();
    visible.sort_by(|a, b| {
        a.pos
            .distance_squared(cam_pos)
            .total_cmp(&b.pos.distance_squared(cam_pos))
    });
    visible.truncate(MAX_POINT_LIGHTS);

    let count = visible.len() as i32;
    if let Some(loc) = gl.get_uniform_location(prog, "u_num_point_lights") {
        gl.uniform_1_i32(Some(&loc), count);
    }
    if visible.is_empty() {
        return;
    }
    let mut pos_data: Vec<f32> = Vec::with_capacity(visible.len() * 4);
    let mut col_data: Vec<f32> = Vec::with_capacity(visible.len() * 4);
    for l in visible {
        pos_data.extend_from_slice(&[l.pos.x, l.pos.y, l.pos.z, l.range_m]);
        col_data.extend_from_slice(&[l.color.x * boost, l.color.y * boost, l.color.z * boost, 1.0]);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_point_light_pos") {
        gl.uniform_4_f32_slice(Some(&loc), &pos_data);
    }
    if let Some(loc) = gl.get_uniform_location(prog, "u_point_light_col") {
        gl.uniform_4_f32_slice(Some(&loc), &col_data);
    }
}

pub(crate) fn compute_light_vp(min: [f32; 3], max: [f32; 3], sun_dir: Vec3) -> Mat4 {
    let vmin = Vec3::from_array(min);
    let vmax = Vec3::from_array(max);
    let center = 0.5 * (vmin + vmax);
    let radius = ((vmax - vmin).length() * 0.5).max(5.0);
    let eye = center + sun_dir * (radius * 2.5);
    let up = if sun_dir.z.abs() > 0.97 {
        Vec3::Y
    } else {
        Vec3::Z
    };
    let light_view = Mat4::look_at_rh(eye, center, up);
    let r = radius * 1.45;
    let light_proj = Mat4::orthographic_rh_gl(-r, r, -r, r, 0.2, radius * 5.5);
    light_proj * light_view
}

fn compile_program(
    gl: &glow::Context,
    vs_src: &str,
    fs_src: &str,
) -> Result<glow::Program, String> {
    // SAFETY: Caller has active OpenGL 3.3 Core context; handles deleted on error.
    unsafe {
        let prog = gl
            .create_program()
            .map_err(|e| format!("create program: {e}"))?;
        let vs = compile_shader(gl, glow::VERTEX_SHADER, vs_src)?;
        let fs = match compile_shader(gl, glow::FRAGMENT_SHADER, fs_src) {
            Ok(s) => s,
            Err(e) => {
                gl.delete_shader(vs);
                gl.delete_program(prog);
                return Err(e);
            }
        };
        gl.attach_shader(prog, vs);
        gl.attach_shader(prog, fs);
        gl.link_program(prog);
        gl.detach_shader(prog, vs);
        gl.detach_shader(prog, fs);
        gl.delete_shader(vs);
        gl.delete_shader(fs);
        if !gl.get_program_link_status(prog) {
            let log = gl.get_program_info_log(prog);
            gl.delete_program(prog);
            return Err(format!("Shader link error: {log}"));
        }
        Ok(prog)
    }
}

unsafe fn compile_shader(
    gl: &glow::Context,
    shader_type: u32,
    src: &str,
) -> Result<glow::Shader, String> {
    let shader = gl
        .create_shader(shader_type)
        .map_err(|e| format!("create shader: {e}"))?;
    gl.shader_source(shader, src);
    gl.compile_shader(shader);
    if !gl.get_shader_compile_status(shader) {
        let log = gl.get_shader_info_log(shader);
        gl.delete_shader(shader);
        return Err(format!("Shader compile error: {log}"));
    }
    Ok(shader)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renderer_resize_and_sun_math() {
        let mut r = GlRenderer::new(0, 0);
        assert_eq!(r.status().viewport_width, 1);
        r.resize(1280, 720);
        assert_eq!(r.status().viewport_width, 1280);
        assert_eq!(r.status().viewport_height, 720);
        let sun_dir = r.active_sun_direction();
        assert!((sun_dir.length() - 1.0).abs() < 1e-4);
        assert!(sun_dir.z > 0.1);
    }

    #[test]
    fn render_style_parser() {
        assert_eq!(RenderStyle::parse("Clay").unwrap(), RenderStyle::Clay);
        assert_eq!(RenderStyle::parse("X-Ray").unwrap(), RenderStyle::XRay);
        assert!(RenderStyle::parse("unknown_mode").is_err());
    }

    #[test]
    fn extract_point_lights_groups_emissive_fixtures_and_nudges_ceiling_lights() {
        use estisketch_3d_core::mesh::{MeshBuilder, PartFlags};
        use estisketch_3d_core::BuiltSceneMesh;

        let mut bulb1 = MeshBuilder::new();
        bulb1.push_oriented_box(
            Vec3::new(0.0, 0.0, 2.40),
            0.0,
            Vec3::ZERO,
            Vec3::splat(0.10),
        );
        let mut bulb2 = MeshBuilder::new();
        bulb2.push_oriented_box(
            Vec3::new(0.4, 0.0, 2.40),
            0.0,
            Vec3::ZERO,
            Vec3::splat(0.10),
        );
        let mut wall_part = MeshBuilder::new();
        wall_part.push_oriented_box(
            Vec3::new(0.0, 0.0, 1.0),
            0.0,
            Vec3::ZERO,
            Vec3::new(2.0, 0.15, 2.4),
        );

        let mesh = BuiltSceneMesh {
            parts: vec![
                bulb1
                    .into_part(
                        "fx_chan",
                        "fixture",
                        "lvl_1",
                        "Diffuser",
                        PartFlags {
                            is_roof_or_ceiling: true,
                            is_wall: false,
                        },
                        estisketch_3d_core::materials::light_diffuser_material(),
                    )
                    .unwrap(),
                bulb2
                    .into_part(
                        "fx_chan",
                        "fixture",
                        "lvl_1",
                        "Diffuser",
                        PartFlags {
                            is_roof_or_ceiling: true,
                            is_wall: false,
                        },
                        estisketch_3d_core::materials::light_diffuser_material(),
                    )
                    .unwrap(),
                wall_part
                    .into_part(
                        "w_1",
                        "wall",
                        "lvl_1",
                        "RightFace",
                        PartFlags {
                            is_roof_or_ceiling: false,
                            is_wall: true,
                        },
                        estisketch_3d_core::materials::wall_finish_material("Drywall", None),
                    )
                    .unwrap(),
            ],
            ..BuiltSceneMesh::default()
        };

        let lights = extract_point_lights(&mesh);
        assert_eq!(lights.len(), 1);
        let light = &lights[0];
        assert_eq!(light.level_id, "lvl_1");
        assert!(light.is_roof_or_ceiling);
        assert!((light.pos.x - 0.2).abs() < 1e-4);
        assert!((light.pos.z - (2.40 - 0.06)).abs() < 1e-4);
        assert!(light.range_m >= 4.5);
        assert!(light.color.min_element() > 0.5);
    }

    #[test]
    fn walkthrough_mode_keeps_ceilings_visible_even_with_dollhouse_level() {
        let mut r = GlRenderer::new(800, 600);
        r.auto_hide_roofs = true;
        r.dollhouse_level_id = Some("lvl_1".into());
        r.camera.set_mode(CameraMode::Orbit);
        assert!(r.active_pick_filter().hide_roofs);

        r.camera.set_mode(CameraMode::Walkthrough);
        let filter = r.active_pick_filter();
        assert!(!filter.hide_roofs);
        assert_eq!(filter.dollhouse_level_id.as_deref(), Some("lvl_1"));
    }

    #[test]
    fn scene_frag_writes_geometric_normal_for_ssao_and_crease_ink() {
        assert!(
            shaders::SCENE_FRAG.contains("frag_normal = vec4(normalize(geom_n) * 0.5 + 0.5, 1.0);")
        );
        assert!(!shaders::SCENE_FRAG.contains("frag_normal = vec4(normalize(n) * 0.5 + 0.5, 1.0);"));
    }

    #[test]
    fn active_sun_direction_respects_compass_override_and_fallback() {
        let mut r = GlRenderer::new(800, 600);
        r.sun.north_angle_deg = 90.0;
        let fallback = r.active_sun_direction();
        assert!((fallback - sun_direction_from_time(90.0, r.time_of_day_hour)).length() < 1e-5);

        r.sun_angles_override = Some((0.0, 0.0));
        let overridden = r.active_sun_direction();
        assert!((overridden - Vec3::X).length() < 1e-5);

        r.sun_angles_override = None;
        let restored = r.active_sun_direction();
        assert!((restored - fallback).length() < 1e-5);
    }

    #[test]
    fn collect_needed_texture_ids_returns_only_referenced_and_optional_ground_maps() {
        let ids_empty_no_ground = collect_needed_texture_ids(&[], false);
        assert!(ids_empty_no_ground.is_empty());

        let ids_empty_with_ground = collect_needed_texture_ids(&[], true);
        assert_eq!(ids_empty_with_ground.len(), 3);
        assert!(ids_empty_with_ground.contains("builtin/grass/albedo"));
        assert!(ids_empty_with_ground.contains("builtin/grass/normal"));
        assert!(ids_empty_with_ground.contains("builtin/grass/roughness"));
    }

    #[test]
    fn render_quality_dusk_factor_and_shader_polish_invariants() {
        assert_eq!(
            RenderQuality::parse("performance").unwrap(),
            RenderQuality::Performance
        );
        assert_eq!(
            RenderQuality::parse("standard").unwrap(),
            RenderQuality::Standard
        );
        assert_eq!(
            RenderQuality::parse("studio").unwrap(),
            RenderQuality::Studio
        );
        assert!(RenderQuality::parse("invalid_tier").is_err());

        let mut r = GlRenderer::new(800, 600);
        assert_eq!(r.render_quality, RenderQuality::Studio);
        r.sun_angles_override = Some((180.0, 55.0));
        assert!(r.effective_dusk_factor() < 0.01);
        r.sun_angles_override = Some((180.0, -5.0));
        assert!(r.effective_dusk_factor() > 0.99);

        assert!(shaders::SCENE_FRAG.contains("POISSON"));
        assert!(shaders::COMPOSITE_FRAG.contains("aces_filmic"));
        assert!(shaders::COMPOSITE_FRAG.contains("agx_filmic"));
        assert!(shaders::COMPOSITE_FRAG.contains("FXAA"));
        assert!(shaders::BLOOM_EXTRACT_FRAG.contains("threshold"));
        assert!(shaders::BLOOM_BLUR_FRAG.contains("u_dir"));
    }
}
