# EstiSketch Native Rust Ray Tracing Renderer (`estisketch_3d_rt`)

**Target Window:** Post-1.0 / Pre-2.0 (`v1.1` – `v1.5`)  
**Status:** Planned / Architectural Specification  
**Related Docs:** `docs/native_3d_architecture.md`, `docs/blender_standalone_plan.md`, `TODO.md`

---

## 1. Executive Summary & Architectural Policy

EstiSketch 1.0 ships with two complementary 3D workflows:
1. **Real-Time OpenGL Viewport (`estisketch_3d_gl`):** Fast, interactive 3D editing and walkthroughs powered by `estisketch_3d_core`.
2. **Blender Bridge (`blender_bridge/`):** Live Sync and `.glb` export to Blender Cycles for users who need advanced studio rendering, custom landscaping, or animation.

To remove the mandatory Blender dependency for users who simply want clean, photorealistic architectural stills out of the box, EstiSketch will introduce a dedicated, multi-threaded CPU path-tracing crate (`estisketch_3d_rt`) during the `v1.x` lifecycle.

### Core Design Constraints
* **Zero External Runtime Dependencies by Default:** Pure Rust CPU rendering via `rayon` ensures single-binary portability across Linux (AppImage, `.deb`), Windows (`.exe` installer), and macOS without GPU driver incompatibilities.
* **Single Source of Truth:** All structural geometry (`mesher.rs`), openings (`openings.rs`), procedural cabinets/fixtures (`cabinets.rs`, `fixtures.rs`), `.glb` assets (`assets.rs`), and PBR materials (`materials.rs`) come directly from `estisketch_3d_core`.
* **Non-Destructive Coexistence:** Neither `estisketch_3d_gl` nor `blender_bridge/` is deprecated or removed; `estisketch_3d_rt` is added as an on-demand **"Render Image"** workflow.

---

## 2. Crate & Module Architecture

```text
rust/
├── Cargo.toml
└── crates/
    ├── estisketch_3d_core/          # Shared scene, geometry, materials & acceleration
    │   └── src/
    │       ├── bvh.rs               # [NEW v1.1] SAH BVH over Mesh & .glb instances
    │       ├── mesh.rs              # Read-only vertex/normal/UV/index buffer slices
    │       ├── materials.rs         # PBR material definitions (albedo, roughness, metallic, glass, emission)
    │       ├── openings.rs          # Window/door bounds reused as light portals
    │       └── picking.rs           # [UPDATED v1.1] Accelerated via bvh.rs
    │
    ├── estisketch_3d_gl/            # Existing OpenGL real-time viewport (unchanged)
    │   └── src/camera.rs            # Camera parameters shared with estisketch_3d_rt
    │
    ├── estisketch_3d_rt/            # [NEW v1.2] Offline/Progressive CPU Path Tracer
    │   ├── Cargo.toml               # Depends on estisketch_3d_core, rayon, optional oidn
    │   └── src/
    │       ├── lib.rs               # Public RenderJob, RenderConfig, RenderProgress API
    │       ├── accel.rs             # Two-level TLAS/BLAS scene wrapper over estisketch_3d_core::bvh
    │       ├── camera.rs            # Thin-lens / pinhole ray generation matching camera.rs
    │       ├── sky.rs               # Hosek-Wilkie / Preetham physical sun & sky + compass north offset
    │       ├── portals.rs           # Window portal sampling (Next Event Estimation)
    │       ├── bsdf.rs              # Cook-Torrance GGX, Lambertian diffuse, architectural glass
    │       ├── integrator.rs        # Multi-bounce path tracer + AOV output (Albedo, Normal)
    │       ├── tonemap.rs           # ACES Filmic / AgX tone mapping + sRGB encoding
    │       └── denoise.rs           # [v1.5] Optional Intel OIDN integration (--features denoiser)
    │
    └── estisketch_3d_py/            # [UPDATED v1.4] PyO3 bindings for async tile rendering
        └── src/lib.rs               # PyRenderJob (poll_tiles, get_rgba_buffer, cancel)
```

---

## 3. Data Flow & Rendering Pipeline

### 3.1 Scene Snapshot & Acceleration (`v1.1`)
When the user triggers **Render Image**, `estisketch_3d_core::Engine` already holds the compiled `SceneIR` meshes and `.glb` asset buffers:
1. **Bottom-Level Acceleration Structures (BLAS):** Built once per unique `.glb` asset (`assets.rs`) and once for the structural building mesh (`mesher.rs`).
2. **Top-Level Acceleration Structure (TLAS):** Built over transformed furniture/fixture instances and structural sub-meshes using a Surface Area Heuristic (SAH) split builder (`bvh.rs`).
3. **Portal Extraction:** Exterior windows and glass doors from `openings.rs` are registered as oriented bounding quads (`portals.rs`) so interior bounce rays can importance-sample natural sky/sun light entry points.

### 3.2 Tile-Based Progressive Integrator (`v1.2` – `v1.3`)
To keep the GTK 4 UI responsive at 60 FPS while rendering at 1080p–4K:
* **Tile Subdivision:** The target framebuffer is split into `32x32` (or `64x64`) pixel tiles.
* **Parallel Execution:** `rayon::par_iter()` processes tiles across all available CPU cores, checking an `AtomicBool` cancellation token between samples.
* **Progressive Passes:**
  * **Pass 1 (Preview):** 1 sample per pixel (spp) across all tiles so the user sees immediate framing and lighting feedback in `< 0.5s`.
  * **Refinement Passes:** Accumulate samples in linear HDR `f32` RGB buffers until reaching the preset target (`Draft = 32 spp`, `Standard = 128 spp`, `Presentation = 512 spp`).

### 3.3 Architectural Lighting & Material Shortcuts
Architectural interiors suffer from high variance if treated like generic path-tracing scenes. `estisketch_3d_rt` uses three domain-specific optimizations:
1. **Transparent Shadow Rays for Architectural Glass:** Window panes and glass shower doors (`transmission > 0.5`, thin-walled flag) attenuate shadow rays by their tint/Fresnel factor rather than blocking direct sunlight. This eliminates the need for caustics to light rooms through closed windows.
2. **Next Event Estimation (NEE) with Window Portals:** At every diffuse bounce inside a room, the integrator explicitly samples:
   * Direct sun visibility (modulated by compass north angle and sun elevation).
   * Sky dome radiance routed through the nearest exterior window portals (`openings.rs`).
   * Emissive ceiling/wall light fixtures (`materials.rs` emission property).
3. **Russian Roulette Termination:** Paths terminate probabilistically after bounce 2 (`max_bounces = 4` default) based on throughput luminance to avoid wasted work in dark corners.

---

## 4. Python FFI & GTK 4 Integration (`v1.4`)

### 4.1 PyO3 Interface (`estisketch_3d_py`)
```python
# Conceptual Python usage from View3D/photo_render_dialog.py
job = estisketch_3d_py.start_photo_render(
    engine_handle,
    camera_state,
    width=1920,
    height=1080,
    samples=128,
    sun_azimuth_deg=135.0,
    sun_elevation_deg=42.0,
    exposure=1.0,
)

# Polled via GLib.timeout_add(50, ...) on the GTK main loop:
status = job.poll()  # -> RenderStatus(completed_tiles, total_tiles, is_done, dirty)
if status.dirty:
    rgba_bytes = job.copy_tonemapped_rgba()  # Always tone-mapped & sRGB-encoded
    update_gtk_picture(rgba_bytes)
```

### 4.2 GTK 4 `PhotoRenderDialog`
* **Entry Point:** **"Render Image"** button in the 3D toolbar next to **"Open in Blender"**.
* **Controls:**
  * Quality Preset (`Draft 32 spp`, `Standard 128 spp`, `Presentation 512 spp`).
  * Resolution (`1280x720`, `1920x1080`, `2560x1440`, `3840x2160`).
  * Sun Time-of-Day / Azimuth & Elevation sliders (synced with EstiSketch's compass).
  * Exposure (`EV`) slider (re-applies tone mapping instantaneously on the HDR buffer without re-rendering).
  * **Save Image...** (PNG / JPEG) and **Cancel** buttons.

---

## 5. Denoising & Packaging Strategy (`v1.5`)

* **Auxiliary Buffers:** During Pass 1, the integrator writes first-hit diffuse **Albedo** and **World Normal** buffers (`Vec<[f32; 3]>`).
* **Intel Open Image Denoise (`oidn`):**
  * Gated behind `--features denoiser` in `estisketch_3d_rt/Cargo.toml` so local developer builds (`cargo build`) remain pure Rust with zero C++ toolchain friction.
  * Enabled in release CI workflows (`packaging/build_pyinstaller_appimage.sh`, `packaging/build_deb.py`, `packaging/build_windows_installer.ps1`) and verified in `packaging/qa_packaging.py`.
  * Runs once upon render completion (or on user toggle), transforming a 32-sample render into a clean architectural still in ~1–3 seconds.

---

## 6. Milestone & Verification Matrix

| Milestone | Deliverable | Primary Verification |
| :--- | :--- | :--- |
| **v1.1** | `bvh.rs` in `estisketch_3d_core` + BVH-backed `picking.rs` | Unit tests for ray-triangle/AABB hits + picking benchmark on `20_executive_two_story_custom_estate.esk` |
| **v1.2** | `estisketch_3d_rt` crate (camera, sky, GGX/diffuse BRDF, glass shadow attenuation) | Headless Rust test rendering `01_tiny_studio_cabin.esk` to PNG |
| **v1.3** | Multi-bounce GI, window light portals, ACES/AgX tone mapping | Visual comparison on `16_two_story_open_to_below_foyer.esk` |
| **v1.4** | `PyRenderJob` in `estisketch_3d_py` + GTK 4 `PhotoRenderDialog` | UI responsiveness & cancellation tests in `tests/test_view_3d_render.py` |
| **v1.5** | Optional OIDN denoiser + AppImage/Windows/deb packaging | `packaging/qa_packaging.py` bundle audit across platforms |