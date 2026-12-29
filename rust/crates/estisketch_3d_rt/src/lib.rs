//! Pure-Rust multi-core CPU path tracer for EstiSketch architectural stills.
//!
//! Shares geometry, PBR material definitions, camera math, light portals, and SAH BVH
//! acceleration directly from [`estisketch_3d_core`], with zero OpenGL, GTK, or Python
//! dependencies.
//!
//! All world coordinates and distances are in centered **meters** (right-handed **Z-up**).

pub mod bsdf;
pub mod camera;
pub mod integrator;
pub mod job;
pub mod lights;
pub mod portals;
pub mod procedural;
pub mod rng;
pub mod sky;
pub mod textures;
pub mod tonemap;

pub use bsdf::{
    dielectric_f0, distribution_ggx, evaluate_cook_torrance, fresnel_schlick, geometry_smith_ggx,
    glass_shadow_transmittance_per_face, pdf_cook_torrance, sample_cook_torrance,
    sample_cosine_hemisphere, sample_ggx_half_vector, BsdfSample,
};
pub use camera::RtCamera;
pub use integrator::{
    default_gentle_thread_count, detected_cpu_threads, encode_rgba8_preview, render_image,
    render_image_cancellable, resolve_render_thread_count, shade_primary_ray, trace_path,
    trace_path_with_aov, trace_shadow_transmittance, PathSample, RenderConfig, RenderOutput,
    RtScene,
};
pub use job::{RenderJob, RenderProgress};
pub use lights::{EmissiveLightSet, EmissiveTriangle, LightSample};
pub use portals::{PortalSample, PortalSet};
pub use procedural::evaluate_procedural_srgb;
pub use rng::{orthonormal_basis, Rng};
pub use sky::{PreethamSky, SkyConfig, SunConfig};
pub use textures::{transform_uv, CpuTexture, TextureLibrary};
pub use tonemap::{
    aces_filmic, agx, apply_tone_map, encode_rgba8, encode_rgba8_post, reinhard,
    PostProcessSettings, ToneMapper,
};
