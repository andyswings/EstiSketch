//! Pure-Rust multi-core CPU path tracer for EstiSketch architectural stills.
//!
//! Shares geometry, PBR material definitions, camera math, and SAH BVH acceleration
//! directly from [`estisketch_3d_core`], with zero OpenGL, GTK, or Python dependencies.
//!
//! All world coordinates and distances are in centered **meters** (right-handed **Z-up**).

pub mod bsdf;
pub mod camera;
pub mod integrator;
pub mod lights;
pub mod rng;
pub mod sky;
pub mod textures;

pub use bsdf::{
    dielectric_f0, distribution_ggx, evaluate_cook_torrance, fresnel_schlick, geometry_smith_ggx,
    glass_shadow_transmittance_per_face,
};
pub use camera::RtCamera;
pub use integrator::{
    encode_rgba8_preview, render_image, render_image_cancellable, shade_primary_ray,
    trace_shadow_transmittance, RenderConfig, RenderOutput, RtScene,
};
pub use lights::{EmissiveLightSet, EmissiveTriangle, LightSample};
pub use rng::{orthonormal_basis, Rng};
pub use sky::{PreethamSky, SkyConfig, SunConfig};
pub use textures::{transform_uv, CpuTexture, TextureLibrary};
