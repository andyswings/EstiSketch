# TODO / Backlog

> See [docs/unified\_master\_plan.md](docs/unified_master_plan.md) for the canonical product roadmap, Free/Pro/AI tier boundaries, codebase audit, and release stages (Stages 1–6). Commercial Pro backlog items live in the sibling `estisketch-pro` repository (`estisketch-pro/TODO.md`).

## 🚀 Stage 1 — v1.0 Free Public Launch (Testing Underway)

*(No open Stage 1 backlog items — see **Done** below.)*

## 💰 Stage 2 — v1.0 Pro Commercial Launch (Host & Website Hooks)

*(No open Stage 2 backlog items — see **Done** below.)*

## 🏗️ Stage 3 — v1.1 Core Builder Expansion & Native Ray Tracing

*(No open Stage 3 backlog items — see **Done** below.)*

## 🏗️ Stage 4 — v1.2 Core Builder Expansion & Native Ray Tracing

*(No open Stage 4 backlog items — see **Done** below.)*

#### Milestone v1.2.5 — Cross-Platform Packaging & Documentation Polish

- [ ] Packaging & CI Verification: Verify core `estisketch_3d_rt` builds cleanly and passes checks in `packaging/build_pyinstaller_appimage.sh`, `packaging/build_deb.py`, `packaging/build_windows_installer.ps1`, and `packaging/qa_packaging.py` (no bundled denoiser libraries required in Free).
- [ ] Documentation & Release Notes: Document the OpenGL 3.3 default viewport, opt-in native preview rendering, Blender 3D export / Cycles for advanced offline rendering, and Pro production rendering capabilities in `help_content.py` and `README.md`.



- [ ] Trade-focused YouTube walkthroughs and wiring the published channel/playlist URL into `VIDEO_TUTORIALS_URL` (`src/EstiSketch/version.py`).

## ✨ Stage 5 — v1.3 Asset Ecosystem & Presentation Polish

*Goal: User-extensible 3D asset ecosystem (`A4–A5`), studio drafting/UI polish, and codebase modularization.*

- [ ] 3D Asset Library Phases A4–A5 (`docs/3d_asset_library_plan.md`: 4-step `.glb`/`.obj` Import Wizard with zero Blender dependency + `.esk` asset embedding + `.esk-pack` Pack Manager & initial downloadable release packs).
- [ ] Dark mode toggle & UI/canvas Themes.
- [ ] Colors by layer.
- [ ] Line weights/types control on screen (10-category print line weights already exist in `estisketch-pro`).
- [ ] 2D rendering styles (sketch, blueprint, presentation; 3D `Textured`/`Clay`/`Sketch`/`X-Ray` styles already complete).
- [ ] Ceiling texture patterns in 3D (deferred from 2D Phase 4).
- [ ] Saved named 3D camera views / perspectives (active camera/style state saves in `views.json` + 6 standard presets; add multi-bookmark UI).
- [ ] Vertical / angled 3D section cuts (slice through building; horizontal dollhouse level slicing & auto-hide roofs already complete).
- [ ] Photorealistic in-app 3D rendering polish (optional; real-time SSAO + one-click live Blender sync already complete).
- [ ] OBJ export for 3D models (if still desired alongside existing `.glb` export).
- [ ] Radial/diameter dimensions.
- [ ] Text styles (save and reuse formatting).
- [ ] Live associative dimension updates (live drawing preview & chain segment editing exist; link dimensions to walls).
- [ ] Moldings (crown, chair rail, selectable casing/baseboard profiles; 2D/3D baseboards & 3D casings already exist).
- [ ] Backsplash patterns & wall tile layouts (floor tile patterns already complete).
- [ ] Favorites/palette (quick access to tools & fixtures).
- [ ] Global command/object search palette (`Ctrl+K`; Layers panel & Fixture browser search already exist).
- [ ] Inline modeless measurement input (type exact dimensions directly while drawing; `LengthInputDialog` & chain double-click already exist).
- [ ] Customizable UI.
- [ ] Parametric objects with general user-defined rules & constraints (doors/windows/stairs/roofs/cabinets are already parametric).
- [ ] Smart guides (equal-spacing / distribution suggestions; alignment, face-flush, & tangent guides already exist).
- [ ] Polar object snap tracking.
- [ ] Clean up and split oversized codebase modules (`Dialogs/properties_dock.py`, `Canvas/events_selection.py`, `Canvas/canvas_draw.py`, and legacy roof solver wrappers).

## ⚡ Stage 6 — v2.0 Free Version Upgrade

- [ ] Add support for multiple languages.
- [ ] Dormer drawing capability (popup/shed dormers and standard gable/hip dormers) *(Free)*.
- [ ] Add option to display or hide object names in the plan.
- [ ] Add dark mode

## ⚡ Stage 7 — v2.0 Paid / Major Platform Upgrades

*Goal: Foundational performance, code-compliance, and platform upgrades.*

- [ ] Add support for brick and block walls. Should be able to do takeoffs for these 
- [ ] Benchmark critical paths and selectively migrate hot 2D geometry, snapping, and file I/O paths to Rust.
- [ ] Expanded IRC/IBC code compliance checking (11 architectural layout checks already complete in `geometry/design_checks.py`).
- [ ] Advanced roof join tools.
- [ ] Built-in Excel (`.xlsx`) workbook preview & light editor in `estisketch-pro` (multi-tab worksheet preview with live formulas, column/sheet visibility toggles, and inline cell adjustments prior to export).
- [ ] Native macOS Apple Developer signing & notarization (native `.pkg` packaging & CI builds complete; signing/notarization contingent on Apple Developer enrollment).

## ⚪ Deferred / Out-of-Scope (Beyond v1.x 1–4 Unit Residential Guardrail)

*Explicitly parked to keep EstiSketch fast, focused, and free of enterprise/civil bloat.*

- [ ] Structural analysis (FEA, loads, stresses), Material properties database (steel, concrete, wood), Full structural load calculations, Stress/strain analysis.
- [ ] Energy analysis (Manual J heating/cooling loads), Circuit calculations (electrical), Pipe routing (plumbing), Duct design (HVAC).
- [ ] Site plans (property boundaries), Terrain modeling (contours, slopes), Landscaping (trees, plants, hardscape), Parking/driveways, Fencing, Pools/water features, Grading (elevation changes).
- [ ] Heavy / proprietary CAD-BIM formats: DWG import & export, IFC import & export (BIM), SketchUp (`.skp`) import, CSV data import.
- [ ] External community forum & non-marketing video tutorials.

## 🐛 Known Bugs / FIXMEs

*(No open bugs — see **Done** below.)*

## Done ✅ (latest first)

- [x] **AppImage `xkbcommon` Crash Fix (`XKB_CONFIG_ROOT` + Bundled `xkeyboard-config`) (2026-12-18)**:
  - `packaging/build_pyinstaller_appimage.sh` now bundles a symlink-dereferenced `xkeyboard-config` fallback into `$APPDIR/usr/share/X11/xkb/` (preferring `$CONDA_PREFIX/share/xkeyboard-config-2`, then `$CONDA_PREFIX/share/X11/xkb`, `/usr/share/xkeyboard-config-2`, and `/usr/share/X11/xkb`, failing if `rules/evdev` cannot be found).
  - `packaging/build_pyinstaller_appimage.sh` (generated `AppRun`), `packaging/AppRun`, and `packaging/AppRun.fat` now export `XKB_CONFIG_ROOT` when unset, preferring host `/usr/share/X11/xkb/rules/evdev`, then `/usr/share/xkeyboard-config-2/rules/evdev`, then `$HERE/usr/share/X11/xkb/rules/evdev`, while preserving any user-supplied value.
  - Added `XKB_CONFIG_ROOT` / fallback bundle manifest checks, `check_apprun_xkb()`, and `xkbcommon: ERROR` stderr detection in `packaging/qa_packaging.py`, plus unit tests (including heredoc execution for override and default resolution) in `tests/test_packaging_qa.py`.

- [x] **Bumped EstiSketch Release Version to `1.1.2` (2026-12-18)**:
  - Synchronized `1.1.2` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `RELEASE_NOTES.md`, `README.md`, `site/index.html`, `tests/test_basic.py`, and `tests/test_stage1_polish.py` for the `openpyxl` bundling release.

- [x] **Bundled `openpyxl` Across Host Installer Manifests, CI, and Packaging QA (2026-12-18)**:
  - Added `openpyxl` to Windows/macOS Conda/Constructor/Pixi manifests (`construct.yaml`, `conda-recipe/meta.yaml` under `requirements.run` and `test.imports`, `pixi.toml`), Linux PyInstaller AppImage (`packaging/estisketch.spec` collecting `openpyxl` and `et_xmlfile`), Debian recommends (`packaging/build_deb.py`), Flatpak wheel vendoring and manifest (`packaging/build_flatpak.py`, `packaging/flatpak/io.github.andyswings.EstiSketch.yml`), Snap (`snap/snapcraft.yaml`), and GitHub Actions release builds (`.github/workflows/release.yml`) so `estisketch_pro` Excel (`.xlsx`) export works out of the box.
  - Updated `packaging/qa_packaging.py` manifest checks, Flatpak OSTree verification, and smoke test imports, plus `tests/test_packaging_qa.py` fixtures and coverage (`test_openpyxl_bundled_across_packaging_manifests`).

- [x] **Implemented Interior Artificial 3D Lighting & Walk-Mode Ceiling Fixes (2026-12-18)**:
  - Preserved non-overlapped flat/dropped ceiling regions alongside partial roof clips in `scene_ir/solvers.py` (`solve_room_ceiling_facets_3d`, `_subtract_convex_from_convex_list`), tucked upper-story `Floor` soffits (`FloorSoffit` in `mesher.rs`/`mesh.rs`) with `ceiling_material()` instead of upper-floor textures, and kept ceilings visible in `CameraMode::Walkthrough` even when a Dollhouse floor filter is active (`estisketch_3d_gl/src/lib.rs`).
  - Added GPU point-light extraction (`extract_point_lights`, up to `32` visible lights sorted by distance) and Cook-Torrance interior lighting + self-emissive diffuser glow in `estisketch_3d_gl/src/shaders.rs` and `lib.rs`, raised `light_diffuser_material()` linear emission to `[18.0, 16.0, 12.5]` (`materials.rs`), and added emissive fallback for `"LightDiffuser"` glTF/GLB slots (`assets.rs`).

- [x] **Implemented Native Ray Tracing Milestone v1.2.4 — PyO3 Foreground Tile Rendering & GTK 4 Photo Render UI (2026-12-17)**:
  - Added progressive foreground `RenderJob` and `RenderProgress` (`rust/crates/estisketch_3d_rt/src/job.rs`) rendering `32×32` tiles across `rayon` worker threads in `[1, 1, 2, 4, 8, ...]` passes with per-pixel sample normalization, cooperative cancellation, and instantaneous re-exposure / tone-map updates.
  - Exposed `PyRenderJob` (`poll_json`, `copy_tonemapped_rgba`, `cancel`, GIL-free `wait_json`) and `NativeSceneSession.start_photo_render` (`rust/crates/estisketch_3d_py/src/lib.rs`, `src/EstiSketch/native_3d.py`).
  - Built modal GTK 4 `PhotoRenderDialog` (`src/EstiSketch/View3D/photo_render_dialog.py`) streaming progressive `Gdk.MemoryTexture` updates into `Gtk.Picture` (preview-tier resolutions up to `1280×720`, `Draft 32 spp` / `Standard 128 spp`, `ACES Filmic` / `AgX` / `Reinhard`, `-3.0..+3.0 EV` exposure slider, Cancel button, and PNG/JPEG save via `image_export.write_image_from_rgba`), wired into the 3D HUD bar/Export panel (`View3D/viewport.py`), `File -> Export -> Render Image (Ray Trace)...` (`file_menu.py`, `main.py`), and verified in `tests/test_photo_render.py`.

- [x] **Implemented Native Ray Tracing Milestone v1.2.3 — Global Illumination & Interior Architectural Realism (2026-12-17)**:
  - Extracted exterior window and glazed/open exterior door `LightPortal` quads in `rust/crates/estisketch_3d_core/src/openings.rs`, `mesh.rs`, and `mesher.rs`, paired with `PortalSet` area-weighted sampling and solid-angle MIS PDFs (`rust/crates/estisketch_3d_rt/src/portals.rs`).
  - Added cosine-hemisphere + GGX BSDF importance sampling (`sample_cook_torrance`, `pdf_cook_torrance` in `bsdf.rs`), multi-bounce GI path tracing (`trace_path` with Russian roulette, Fresnel glass reflection/transmission, and power-heuristic portal MIS in `integrator.rs`), and ACES Filmic, AgX, and Reinhard tone mapping + exposure control (`tonemap.rs`).
  - Added thin `NativeSceneSession.render_raytrace_rgba` binding (`estisketch_3d_py/src/lib.rs`, `src/EstiSketch/native_3d.py`) and headless visual regression suite (`tests/test_rt_render.py`) rendering `01_tiny_studio_cabin.esk`, `16_two_story_open_to_below_foyer.esk`, and `house1_gable_2bed_1_5bath_1200sqft.xml` plus interior GI, determinism, tone-mapper, and exposure checks.

- [x] **Implemented Native Ray Tracing Milestone v1.2.2 — Core CPU Path Tracer (`estisketch_3d_rt`) (2026-12-17)**:
  - Shared `Camera3D`, `CameraMode`, `CameraPreset`, `sun_direction_from_time`, and `sun_direction_from_compass` in `rust/crates/estisketch_3d_core/src/camera.rs` (re-exported by `estisketch_3d_gl/src/camera.rs` so GL and RT framing match pixel-for-pixel).
  - Scaffolded pure-Rust `rust/crates/estisketch_3d_rt` (`rayon` tile parallelism) with deterministic per-pixel/sample PRNG (`rng.rs`), `RtCamera` (`camera.rs`), Preetham physical sun & sky dome (`sky.rs`), bilinear sRGB-to-linear `CpuTexture` / `TextureLibrary` (`textures.rs`), Cook-Torrance GGX + Lambertian BRDF and two-face architectural glass shadow attenuation (`bsdf.rs`), power-weighted emissive triangle NEE (`lights.rs`), and cancellable tiled `render_image` / `render_image_cancellable` (`integrator.rs`), verified with 11 unit tests.

- [x] **Implemented Native Ray Tracing Milestone v1.2.1 — Shared Scene Acceleration & Geometry Prep (`estisketch_3d_core`) (2026-12-17)**:
  - Audited and extended `MaterialDef`, `MaterialKey`, `MeshPart`, `BuiltSceneMesh`, and `LoadedGlbPrimitive` (`rust/crates/estisketch_3d_core/src/mesh.rs`, `materials.rs`, `assets.rs`, `scene_ir.rs`) with `emission`, `transmission`, `ior`, `PbrMaterialParams`, architectural glass/emissive diffuser presets, glTF PBR extension parsing, and zero-copy read-only vertex/triangle/index slice accessors.
  - Built shared binned-SAH BVH acceleration (`rust/crates/estisketch_3d_core/src/bvh.rs`) featuring 32-byte `BvhNode`, `LinearBvh`, `MeshBvh` BLAS (structural & `.glb` assets), `SceneBvh` two-level TLAS/BLAS with filtered closest-hit, occlusion, and `any_hit_filtered` glass traversal, `InstanceTlas`, and `benchmark_scene_bvh`.
  - Upgraded `ScenePicker` (`rust/crates/estisketch_3d_core/src/picking.rs`) to trace rays through `SceneBvh` while preserving `PickHit` and `PickFilter` semantics, added `native_3d.benchmark_scene_bvh` (`estisketch_3d_py/src/lib.rs`, `src/EstiSketch/native_3d.py`), and verified parity & benchmarks in Rust unit tests and `tests/test_bvh.py`.

- **2026-12-17**: Added local-only MCP (Model Context Protocol, JSON-RPC 2.0) endpoint (`EstiSketch.mcp`) with zero external dependencies, supporting both headless `stdio` / `stdio`-to-HTTP CLI (`python -m EstiSketch.mcp` / `estisketch --mcp`), an opt-in local Streamable HTTP server (`127.0.0.1`, Origin check, optional Bearer token, GTK main-thread marshaling), a Local MCP Server dialog under Tools and Integrations settings, and tools/resources for querying, rough framing, rooms, openings, cabinetry/fixtures, roofs, layout validation, wall cleanup, building units, and undo/redo (`tests/test_mcp.py`).

- [x] **Bumped EstiSketch Release Version to `1.1.1` (2026-12-17)**:
  - Synchronized `1.1.1` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `RELEASE_NOTES.md`, `README.md`, `site/index.html`, `tests/test_basic.py`, and `tests/test_stage1_polish.py` for the metric/imperial unit consistency bug-fix release.

- [x] **Metric Roof Pitches, Roof Measurements, Callouts & Standalone Dialogs (2026-12-17)**:
  - Added pitch degree/rise conversion (`pitch_rise_to_degrees`, `degrees_to_pitch_rise`, `format_pitch`), `format_length_compact`, and shared `metric_spin_step_digits` helpers (`measurement_utils.py`, `settings_schema.py`), plus reusable GTK4 `LengthSpinAdapter` / `PitchSpinAdapter` controls (`Dialogs/unit_widgets.py`).
  - Updated roof pitch annotations (`Canvas/canvas_draw.py`, `Canvas/roof_solver.py`, `View3D/editor.py`) and roof/roof-line/vaulted-ceiling controls and slope lists (`Dialogs/properties_dock.py`) to display and edit in degrees (`°`) and active metric length units when metric mode is selected.
  - Updated beam/railing/cleanup callouts (`geometry/beams.py`, `geometry/railings.py`, `geometry/wall_cleanup.py`), `LayersPanel`, `Select Object` menu labels, `FixtureBrowser` dimensions, `Beam`/`Column`/`Railing`/`Stair` property readouts, `BuildingUnitsDialog`, `LengthInputDialog`, `WallCleanupDialog`, and `basic_print.py` margin inputs to follow the active unit system, with tests in `tests/test_metric_units.py` and `tests/test_room_tags_and_summary.py`.

- [x] **Metric Support for Door/Window Labels, Room Tags, Project Summary & Property Readouts (2026-12-17)**:
  - Added architectural area (`m²`/`sq ft`) and summary linear (`m`/`ft`/`LF`) formatting helpers (`measurement_utils.py`).
  - Updated canvas door/window dimension labels (`Canvas/canvas_draw.py`), on-canvas room tags and plain-text reports (`geometry/room_summary.py`, `models/building_units.py`), live Project Summary panel/dialog (`Dialogs/summary_panel.py`), and readouts/labels across `Dialogs/properties_dock.py`, `Dialogs/layers_panel.py`, and `Canvas/events_selection.py` to honor the active measurement unit and refresh immediately on `config-changed`, with tests in `tests/test_metric_units.py` and `tests/test_room_tags_and_summary.py`.

- [x] **Unit-Aware Settings Dialog, Near-Meter Snapping & Building Units Button Disambiguation (2026-12-17)**:
  - Disambiguated the Properties dock `"Units..."` button and assignment label as `"Building Units..."` / `"Building unit:"` with a tooltip pointing to Settings for measurement units (`src/EstiSketch/Dialogs/properties_dock.py`).
  - Added scalar unit conversion and major-unit helpers (`measurement_utils.py`), `is_length` field metadata and unit-aware label/tooltip/choice/spinbox formatting (`settings_schema.py`), and live unit-aware spinbuttons/labels in `Dialogs/settings_ui.py` without rounding drift on untouched fields (while keeping internal storage in inches).
  - Updated near-foot wall snapping (`snapping_manager.py`, `Canvas/events_wall.py`), context menu button (`Canvas/events_selection.py`), confirmation dialog (`Dialogs/length_input_dialog.py`), and help tip (`help_content.py`) to snap to and reference the nearest whole meter in metric modes, with unit tests in `tests/test_metric_units.py`, `tests/test_settings_and_schema.py`, and `tests/test_wall_length_snapping.py`.

- [x] **Moved Visible Mastodon Link from Website Header to Footer (`site/index.html`) (2026-12-16)**:
  - Removed the visible Mastodon links from `<header>` (`.nav-links` and `#mobile-menu`) and placed `<a href="https://mastodon.social/@estisketch" target="_blank" rel="me noopener">Mastodon</a>` in `.footer-links` in `site/index.html`, while keeping `<link rel="me" href="https://mastodon.social/@estisketch" />` in `<head>` for verification and preserving the responsive navbar CSS tweaks in `site/styles.css`.

- [x] **Added Mastodon `rel="me"` Verification Link to `site/index.html` (2026-12-16)**:
  - Placed `<link rel="me" href="https://mastodon.social/@estisketch" />` in `<head>` and `<a rel="me" href="https://mastodon.social/@estisketch">Mastodon</a>` in `<header>` (`.nav-links` and `#mobile-menu`) in `site/index.html` with responsive navbar wrapping adjustments in `site/styles.css`.

- [x] **Added Mandatory Website Release Verification Rule to `AGENTS.md` (2026-12-16)**:
  - Documented in Section 6 of `AGENTS.md` that `site/index.html` and `site/script.js` must be audited before every release for matching version strings, supported platform/installer lists, real asset/material/pattern/example counts, current feature/UI copy, screenshots, and valid HTML/JS/asset links.

- [x] **Updated Website (`site/index.html`) to Reflect v1.1.0 Fixture Counts, macOS Installers & Feature Accuracy (2026-12-16)**:
  - Updated fixture counts from `30+` / `30-symbol` to the real **147 fixtures across 14 categories**, added **macOS (`.pkg`)** alongside Linux and Windows in the hero badge, installer strip, and Twitter meta description, and refreshed feature/capability/comparison copy for GGX PBR shading, 28 PBR materials, `.obj`/`.mtl` import, Wall Cleanup & Auto-Heal, 5 railing styles, multi-family units, 8 showcase plans, update notifications, and the `Install from Archive / .py...` modal label.

- [x] **Added In-App Screenshots Gallery to Website (`site/`) (2026-12-16)**:
  - Staged 4 native desktop screenshots into `site/assets/screenshots/` (`screenshot-2d-floorplan.png`, `screenshot-3d-dollhouse.jpg`, `screenshot-3d-walkthrough.jpg`, `screenshot-addon-manager.png`) and added a responsive `#screenshots` 2×2 gallery section + top-nav links in `site/index.html` and `site/styles.css`.
  - Upgraded the shared lightbox in `site/index.html`, `site/styles.css`, and `site/script.js` with `Prev`/`Next` gallery navigation, counter badge, and `Enter`/`Space`/`ArrowLeft`/`ArrowRight` keyboard support.

- [x] **Added `www.estisketch.com` Website Badge & Download Links to `README.md` (2026-12-16)**:
  - Added a clickable `www.estisketch.com` shield badge, intro callout (`https://www.estisketch.com`), and prebuilt installer download link (`https://www.estisketch.com/#download`) to `README.md`.

- [x] **Fixed AppImage Example Project Discovery, Expanded Showcase Examples to 8 Plans & Added Example Projects Gallery (2026-12-16)**:
  - Fixed `src/EstiSketch/sample_projects.py` (`find_examples_root()` now prioritizes valid populated `sys._MEIPASS`, `sys.executable/_internal/examples`, and `APPDIR/usr/share/estisketch/examples` bundles while skipping empty directories), updated `_CURATED_SAMPLES` for all 8 showcase files in `examples/demo_houses/`, and aligned `src/EstiSketch/help_content.py` tutorial sample links.
  - Added 5 showcase `.esk` plans (`curved_sunroom_bay_window`, `cathedral_sloped_chalet`, `modern_flat_roof_loft`, `two_story_open_foyer`, `three_story_spiral_tower`) into `examples/demo_houses/` so all installers bundle 8 showcase homes, and also staged `examples/demo_houses/` into `$APPDIR/usr/share/estisketch/examples/demo_houses/` in `packaging/build_pyinstaller_appimage.sh`.
  - Created searchable `SampleProjectsDialog` (`src/EstiSketch/Dialogs/sample_projects_dialog.py`) wired into `File -> Example Projects Gallery...` (`file_menu.py`, `main.py`, with the redundant `File -> Sample Projects` submenu removed) and the Welcome Panel (`Dialogs/welcome_panel.py`), with `help_content.py` updated and tests in `tests/test_help_and_samples.py`.

- [x] **Bumped EstiSketch Release Version to `1.1.0` (2026-12-16)**:
  - Synchronized `1.1.0` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `RELEASE_NOTES.md`, `README.md`, `site/index.html`, `tests/test_basic.py`, and `tests/test_stage1_polish.py`, verified by `python3 packaging/qa_packaging.py --preflight`.

- [x] **Added Release Update Notification Popup & In-Place Installer Replacement Support (2026-12-16)**:
  - Added headless GitHub Releases checker (`src/EstiSketch/update_checker.py` and release URL constants in `src/EstiSketch/version.py`) with SemVer/pre-release comparison, `ESTISKETCH_DISABLE_UPDATE_CHECK` opt-out, package format detection, and `CHECK_FOR_UPDATES` / `SKIPPED_UPDATE_VERSION` settings (`config.py`, `settings_schema.py`).
  - Added `UpdateNotificationDialog` & `show_update_status_dialog()` (`src/EstiSketch/Dialogs/update_dialog.py`) wired into non-blocking background startup checks (`main.py`), `Help -> Check for Updates...` (`file_menu.py`), clickable download/release-notes links (`estisketch.com/#download` & GitHub Releases), and `Skip This Version` persistence.
  - Updated non-portable installers so running a new installer replaces the prior installed version in-place instead of leaving duplicate installs: set fixed `uninstall_name: EstiSketch` in `construct.yaml` and created `packaging/patch_constructor_upgrade.py` wired into `packaging/build_windows_installer.ps1` (NSIS previous-uninstaller cleanup & EstiSketch directory verification while blocking non-EstiSketch folders) and `packaging/build_macos_installer.sh` (`preinstall` replacement of existing EstiSketch prefixes while preserving unrelated directories), with manifest checks in `packaging/qa_packaging.py` and unit tests in `tests/test_update_checker.py`.
  - Added automatic same-major Pro license carry-over (`src/EstiSketch/pro_license_migration.py`, hooked at startup in `main.py` before plugin discovery, in `Dialogs/update_dialog.py` guidance, and in Windows NSIS / macOS `.pkg` pre-replacement hooks in `packaging/patch_constructor_upgrade.py`) so previously activated Pro licenses migrate seamlessly across minor/patch upgrades (e.g. `1.0.x` → `1.1.x`) while blocking automatic transfer across major-version upgrades (e.g. `1.x` → `2.0.0`).

- [x] **Completed Stage 3 — 3D Asset Library Phases A1–A3, Realistic PBR Materials & Editable OBJ/GLB Fixture Import (2026-12-16)**:
  - Built `tools/asset_pipeline/` generating 87 sculpted Blender 5.3 `.glb` models, 18 new Tier 1 parametric builders in `rust/crates/estisketch_3d_core/src/fixtures.rs`, 147 `manifest.json` v2 entries (3.74 MB total, `< 10 MB`), 128×128 3D thumbnails, and auto-projected `[-0.5, 0.5]` `"polylines"` 2D symbols rendered in `Canvas/render_fixtures.py` with new `decor_plants` and `outdoor_site` categories in `fixtures_catalog.py`.
  - Upgraded the real-time 3D shader (`rust/crates/estisketch_3d_gl/src/shaders.rs`, `lib.rs`, `estisketch_3d_core/src/mesh.rs`, `materials.rs`) to Cook-Torrance GGX PBR + hemisphere environment reflection, 8 new procedural styles (`WoodFine`, `FabricWoven`, `Leather`, `Marble`, `Granite`, `BrushedMetal`, `Porcelain`, `Foliage`), GPU RGBA8 albedo texture upload (`register_texture_rgba` on `TEXTURE1`), and `src/EstiSketch/material_library.py` (28 built-in presets + external image texture, PBR folder, and `.mtl` library importers via `Dialogs/material_importer.py`).
  - Implemented editable multi-material `.obj`/`.mtl` and `.glb`/`.gltf` fixture import (`rust/crates/estisketch_3d_core/src/assets.rs`, `Dialogs/asset_import_dialog.py`, `file_menu.py`, `main.py`, `esk_archive.py`, `project_io.py`) with per-slot material preservation, unit/Z-up/rotation controls, `.esk` embedding, `FixtureBrowserDialog` Grid/List + 3D/2D preview + Favorites/Recents (`Dialogs/fixture_browser.py`), `FixturePropertiesWidget` per-part PBR editing + aspect lock (`Dialogs/properties_dock.py`), and 3D Paint Brush per-slot fixture painting & eyedropper sampling (`View3D/editor.py`, `View3D/viewport.py`); verified in `tests/test_asset_library_v2.py` and `tests/test_obj_fixture_import_and_materials.py`.

- [x] **Implemented Wall Cleanup, Auto-Heal & Automatic 2D/3D Wall Join Improvements (3-way T-junctions and complex mixed-thickness joins) (2026-12-16)**:
  - Created headless wall topology analyzer & cleanup/auto-heal engine in `src/EstiSketch/geometry/wall_cleanup.py` (`analyze_wall_topology()`, `cleanup_and_heal_walls()`, `WallCleanupOptions`, `WallCleanupReport`): removes degenerate short stubs (preserving walls with doors/windows), heals near-miss endpoint-to-endpoint gaps (exact line intersections for corners, midpoints for collinear gaps) and near-miss T-junction gaps, merges overlapping/duplicate and contiguous split collinear walls (with direction/finish/height compatibility checks), re-projects hosted openings to exact world coordinates, and respects locked walls and layers.
  - Upgraded 2D joins (`src/EstiSketch/geometry/wall_joins.py`) with `wall_t_junction_polygon()` and `collect_wall_corner_joins()` improvements for mixed-thickness collinear through-walls (eliminating protruding miter ears), oblique & face-abutted T-junctions (split-vertex and mid-wall), and cyclically ordered 3-way/4-way hubs.
  - Upgraded 3D wall miters (`src/EstiSketch/scene_ir/solvers.py`) with `_solve_t_junction_bevel_angle()` and `compute_level_wall_miters()` Pass 2 for 3-way split-vertex T-junctions, mid-wall T-junctions, and mixed 3-way corners.
  - Added interactive non-modal `WallCleanupDialog` (`src/EstiSketch/Dialogs/wall_cleanup_dialog.py`) wired into `Tools > Clean Up & Heal Walls...` (`file_menu.py`, `main.py`) with baseline/post-mutation undo snapshots and verified everything in `tests/test_wall_cleanup_and_joins.py`.

- [x] **VirtualBox / Linux VM blank-window fix (`GSK_RENDERER=cairo` auto-fallback) (2026-12-16)**: Added `_configure_linux_gtk_runtime()` in `src/EstiSketch/__init__.py` and matching VM/software-GL checks (`LIBGL_ALWAYS_SOFTWARE`, `/sys/class/dmi/id/*`, and VirtualBox/VMware PCI vendor IDs `0x80ee` / `0x15ad`) in `packaging/build_pyinstaller_appimage.sh`, `packaging/AppRun`, and `packaging/AppRun.fat` so GTK 4.16–4.20 automatically uses `GSK_RENDERER=cairo` inside Linux VMs when unset while preserving GPU rendering on bare metal and explicit user overrides; covered in `tests/test_packaging_qa.py`.

- [x] **AppImage Fontconfig fix (`Fontconfig error: Cannot load default config file: File not found`) (2026-12-16)**: `packaging/build_pyinstaller_appimage.sh`, `packaging/AppRun`, and `packaging/AppRun.fat` now bundle a symlink-dereferenced `$APPDIR/etc/fonts` fallback and export `FONTCONFIG_FILE` / `FONTCONFIG_PATH` (preferring host `/etc/fonts/fonts.conf` when present) so conda-forge's `libfontconfig` does not look in its CI build prefix; `packaging/qa_packaging.py` (`check_apprun_fontconfig` + stderr check) and `tests/test_packaging_qa.py` verify this automatically.

- [x] **Added end-to-end HVAC Registers, Diffusers, Return Grilles, Wall Thermostat & Mini-Split symbols across catalog, 2D AIA Cairo rendering, snapping/dragging, Fixture Browser, Blender bridge, SH3D importer, and Rust 3D meshing (2026-12-16)**:
  - Added 7 HVAC symbols under `"mechanical_utility"` in `src/EstiSketch/fixtures_catalog.py` (`hvac_supply_floor`, `hvac_supply_ceiling`, `hvac_supply_wall`, `hvac_return_wall`, `hvac_return_ceiling`, `thermostat_wall`, `mini_split_indoor`), expanding `FIXTURE_CATALOG` from 67 to 74 entries, and updated `fixture_skips_wall_snap()` so ceiling diffusers/returns and floor registers float freely while wall units snap flush to walls.
  - Built 2D AIA drafting symbols in `src/EstiSketch/Canvas/render_hvac.py` wired into Pass 3 of `src/EstiSketch/Canvas/render_fixtures.py` with upright labels across rotations; polished search placeholder & hints in `Dialogs/fixture_browser.py`, `toolbar.py`, and `Resources/tool_hints.py`.
  - Added procedural 3D builders in `rust/crates/estisketch_3d_core/src/hvac_fixtures.rs`, wired into `fixtures.rs`, `lib.rs`, and `mesher.rs`, plus matching Blender bridge geometry (`blender_bridge/estisketch_to_hb5.py`), SH3D keyword mappings (`sh3d_importer.py`), and headless tests (`tests/test_hvac_symbols.py`).

- [x] **Added end-to-end Electrical Symbols (outlets, switches, panels) & Extended Lighting/Safety Symbols across catalog, 2D AIA Cairo rendering, snapping/dragging, Fixture Browser, Properties Dock, Blender bridge, SH3D importer, and Rust 3D meshing (2026-12-16)**:
  - Added `"electrical"` category in `FIXTURE_CATEGORIES` and 16 new symbols in `src/EstiSketch/fixtures_catalog.py` (`outlet_duplex`, `outlet_gfci`, `outlet_quad`, `outlet_240v`, `outlet_weatherproof`, `outlet_floor`, `switch_single`, `switch_3way`, `switch_dimmer`, `electrical_panel`, `electrical_subpanel`, `ceiling_fan`, `pendant_light`, `chandelier`, `exterior_wall_light`, `smoke_detector`), expanding `FIXTURE_CATALOG` from 51 to 67 entries, plus `fixture_skips_wall_snap()`.
  - Built crisp 2D AIA electrical/lighting plan symbols (`src/EstiSketch/Canvas/render_electrical.py` wired into Pass 3 of `src/EstiSketch/Canvas/render_fixtures.py`) with upright labels across rotations and `printing=True` support; updated preview & drag snapping (`Canvas/events_fixture.py`, `Canvas/events_edit.py`), `Dialogs/fixture_browser.py` search/dimensions, `Dialogs/properties_dock.py` compact spin bounds, and toolbar/tool hints.
  - Added multi-part 3D procedural builders (`rust/crates/estisketch_3d_core/src/electrical_fixtures.rs`, `materials.rs`, `fixtures.rs`, `mesher.rs`) with host-wall flush alignment for outlets/switches/panels, ceiling flags for fans/pendants/chandeliers/smoke detectors, matching Blender bridge meshes (`blender_bridge/estisketch_to_hb5.py`), SH3D keyword mappings (`sh3d_importer.py`), and headless tests (`tests/test_electrical_symbols.py`).

- [x] **Added end-to-end standalone Railings / Guardrails (`baluster`, `cable`, `glass`, `horizontal_slat`, `solid_half_wall`) across 2D plan view, Properties Dock, Layers Panel, XML persistence, Multi-Family mirroring, SceneIR, Rust 3D meshing, and 3D viewport editing (2026-12-16)**:
  - Added `RAILING_STYLES`, `RAILING_MATERIALS`, and `Railing` in `src/EstiSketch/components.py`, headless geometry/post-layout/snapping helpers in `src/EstiSketch/geometry/railings.py`, and multi-family unit mirroring support in `src/EstiSketch/models/building_units.py`.
  - Added 2D architectural Cairo rendering (`src/EstiSketch/Canvas/render_railings.py`), chained placement & endpoint/body editing (`src/EstiSketch/Canvas/events_railing.py`), selection/grouping/multi-move/undo/reset wiring, `RailingPropertiesWidget` (`src/EstiSketch/Dialogs/properties_railing.py`), `add_railing.png` icon, `Shift+G` toolbar shortcut, and `<Railings>` XML persistence (`src/EstiSketch/project_io.py`).
  - Added `ParsedRailing`, `RailingIR`, procedural 3D post/rail/baluster/cable/glass/slat/half-wall meshing in `rust/crates/estisketch_3d_core/src/{scene_ir.rs,engine.rs,materials.rs,mesher.rs}`, and 3D viewport drag/elevation/paint support (`src/EstiSketch/View3D/editor.py`); verified with `tests/test_railings.py` and `cargo test`.

- [x] **Completed Light Multi-Family Mode (1–4 units: duplexes, triplexes, quadplexes)** across core modeling, mirrored/linked duplication, combined takeoffs, 2D/3D unit overlays, UI, persistence/undo, and the Plugin API (2026-12-16):
  - Extended `src/EstiSketch/models/building_units.py` with `BuildingUnit` linking/mirroring metadata (`linked_source_id`, `mirror_axis`, `mirror_coord`, `linked`), door/window tuple unit resolution (explicit tag with host-wall fallback), `iter_unit_taggable_objects()`, `mirror_point`/`mirror_angle_deg`/`mirror_angle_rad`/`suggest_mirror_coord()`, `duplicate_unit_mirrored()`, `sync_linked_unit()`/`sync_linked_units()`, and combined framing/drywall/fixture takeoffs (`compute_multi_unit_takeoff()`, `UnitTakeoffItem`, `MultiUnitTakeoffSummary`).
  - Wired `show_unit_overlay`, `building_units` undo/redo (`Canvas/canvas_state.py`), `File > New` reset (`Canvas/project_reset.py`), and backwards-compatible `<BuildingUnits>` / `show_unit_overlay` XML persistence (`project_io.py`).
  - Added 2D Cairo unit color overlays on rooms, walls, and room tags (omitted on `printing=True` in `Canvas/wall_room_renderer.py` & `Canvas/canvas_draw.py`), plus 3D `SceneIR` `unit_id`/`unit_colors`/`show_unit_overlay` parsing and wall color tinting (`scene_ir/parsed.py`, `scene_ir/builder.py`).
  - Built `Dialogs/building_units_dialog.py` (`Tools > Building Units (Multi-Family)...` in `file_menu.py` & `main.py`), added the Unit assignment bar in `Dialogs/properties_dock.py`, unit badges & popover assignment in `Dialogs/layers_panel.py`, and Multi-Unit Takeoff breakdowns in `Dialogs/summary_panel.py`.
  - Exposed multi-family unit creation, tagging, mirrored duplication, linked syncing, summaries, takeoffs, and overlay toggling on `PluginContext` in `plugins/api.py`, with headless tests in `tests/test_building_units.py`.

- [x] Light Multi-Family Mode core (`models/building_units.py`, `project_io.py`, `Canvas/canvas_area.py`): `BuildingUnit` model (max 4 units), `unit_id` tag persisted for every object through the shared object-metadata save/load, `<BuildingUnits>` XML block (omitted for older single-family files), and `compute_unit_summaries()` giving per-unit room area, wall LF, door/window/fixture counts plus a shared/common bucket; tests in `tests/test_building_units.py` (2026-12-16).

- [x] Fixed 3 environment-dependent test failures (`test_face_flush_editing.py`, `test_wall_length_snapping.py`): tests loaded the developer's real `~/.config/estisketch/settings.json` (custom `SNAP_THRESHOLD` of 2.0). Added autouse `tests/conftest.py` fixture that isolates `config.CONFIG_FILE` to a temp path so tests use `DEFAULT_SETTINGS` (2026-12-16).

- [x] Added metric units (`measurement_utils.py`, `settings_schema.py`, `Dialogs/settings_ui.py`, `main.py`, `Canvas/canvas_draw.py`): new Settings > Measurement units choice (imperial, meters, centimeters, millimeters) drives all `MeasurementConverter` labels, typed-length parsing (unit-less numbers use the selected metric unit; `ft/in`, `m`, `cm`, `mm` suffixes always accepted) and 2D ruler labels; model data stays in inches. Tests in `tests/test_metric_units.py` (2026-12-16). Note: spin-button fields in the Properties dock still show inches.

- [x] AppImage smoke-test fix (`libtiff.so.6: undefined symbol: jpeg12_write_raw_data` breaking `import Gtk`): `build_pyinstaller_appimage.sh` now force-bundles conda's libjpeg-turbo 3.x `libjpeg.so.8` over any older host copy PyInstaller resolved, and fails the build if the symbol is missing (2026-12-16).

- [x] AppImage older-distro fix (`wl_fixes_interface` crash on Ubuntu 22.04 / Mint 21.3): bundle `libwayland-client/cursor/egl` into `_internal/` with soname symlinks, exclude host-coupled GL/EGL/GLX/drm/libc/libstdc++ libs in `estisketch.spec`, prepend `_internal` to `LD_LIBRARY_PATH` in AppRun scripts, build the AppImage on `ubuntu-22.04` with GTK 4.20+ from conda-forge (apt GTK 4.6 lacks `Gtk.FileDialog`/`AlertDialog`), and add Wayland-bundle + GLIBC ≤ 2.35 checks to `packaging/qa_packaging.py` (2026-12-16).

### Stage 3 Feature: Per-Room Ceiling Types (`dropped`, `vaulted`, `tray`, `cathedral`, `flat`, `none`) (2026-12-16)

- [x] **Added configurable per-room Ceiling Types across 2D plan view, Properties Dock UI, XML persistence, SceneIR, and Rust 3D meshing**:
  - Added `CEILING_TYPES`, `VAULT_DIRECTIONS`, and backwards-compatible room ceiling fields (`ceiling_drop`, `vault_pitch`, `vault_direction`, `vault_flat_peak`, `tray_border_width`) on `Room` in `src/EstiSketch/components.py` and headless ceiling geometry helpers (`compute_vaulted_ceiling_facets_3d`, `compute_tray_inner_polygon`, `compute_2d_ceiling_overlay`, `effective_dropped_height`) in `src/EstiSketch/geometry/ceilings.py`.
  - Rendered architectural 2D dashed ridge, tray border step, and dropped-soffit indicators in `src/EstiSketch/Canvas/wall_room_renderer.py`, added contextual drop/tray/vault controls and live summary readouts in `src/EstiSketch/Dialogs/properties_dock.py`, and fixed/expanded XML save & load in `src/EstiSketch/project_io.py` so all six ceiling types (including `"none"`) persist cleanly.
  - Extended `ParsedRoom`, `RoomIR`, `solve_room_ceiling_facets_3d`, `solve_room_ceiling_gable_walls_3d`, `solve_column_roof_top_z`, and `rust/crates/estisketch_3d_core/src/{scene_ir.rs,mesher.rs}` to generate 3D lowered dropped-ceiling bulkheads, stepped coffered/tray ceilings, and double-sided gable-sealed vaulted ceilings (`tests/test_ceilings.py`).
- [x] **Added Stage 7 roadmap item for a built-in Excel (`.xlsx`) workbook preview & light editor in `estisketch-pro`** in `TODO.md`.

### Bug Fix: Column Slab Seating & Automatic Roof-Bearing Height Fit (2026-12-16)

- [x] **Kept placed/dragged posts resting completely on floor slabs and seated post tops cleanly against overlying roofs with zero gap**:
  - Added `clamp_column_onto_slab()` in `src/EstiSketch/geometry/columns.py` and wired it into single-column previews/placement (`Canvas/events_column.py`) and drag-snapping (`Canvas/events_edit.py`), plus defaulted `ColumnArrayDialog` and `add_column_array` edge arrays to inset `0.5 * width` from corners and `0.5 * depth` inward from slab edges so posts never hang half off a slab.
  - Added `Column.fit_to_roof` (default `True`, serialized in XML `project_io.py`, parsed in `scene_ir/parsed.py`, toggleable in `Dialogs/properties_column.py`) and `solve_column_roof_top_z()` in `src/EstiSketch/scene_ir/solvers.py` + `builder.py` so supporting posts automatically extend or trim to seat flush against shed, gable, hip, and sloped roof undersides (respecting overlying beams and flat ceilings).

### Stage 3 Feature: Structural & Decorative Beams (2026-12-16)

- [x] **Added end-to-end 2D/3D Beams (`load_bearing`, `decorative`, `cantilever`, `header`, `ridge`) across canvas, UI, XML persistence, SceneIR, Rust 3D meshing, and 3D editor**:
  - Added `Beam`, `BEAM_TYPES`, `BEAM_MATERIALS` (`wood`, `lvl`, `glulam`, `cedar`, `painted_wood`, `steel`, `concrete`), and `BEAM_PROFILES` (`rectangular`, `i_beam`, `box`) in `src/EstiSketch/components.py`, plus headless span/cantilever/hit-test, column/wall support snapping, and callout formatting in `src/EstiSketch/geometry/beams.py`.
  - Added 2D architectural dashed beam rendering, centerlines, cantilever bearing ticks, upright callouts, live placement previews, and endpoint selection handles in `src/EstiSketch/Canvas/render_beams.py` and `src/EstiSketch/Canvas/canvas_draw.py`.
  - Added 2-click `add_beam` drawing tool, endpoint handle drag-resizing with column/wall snapping, body drag, undo/redo, multi-move, object groups, and context actions (`Flip Cantilevers / Ends`, `Flush Beam to Ceiling`) across `src/EstiSketch/Canvas/{events_beam.py,canvas_area.py,canvas_events.py,canvas_state.py,canvas_tool.py,canvas_groups.py,events_edit.py,events_selection.py,multi_move.py,project_reset.py}`.
  - Added `BeamPropertiesWidget` (`src/EstiSketch/Dialogs/properties_beam.py`), `"beam"` tab & filter in `Dialogs/properties_dock.py` and `Dialogs/layers_panel.py`, 48×48 icon `src/EstiSketch/Icons/add_beam.png`, `"structural"` toolbar flyout item (`src/EstiSketch/toolbar.py`), shortcut `Shift+B` and `Esc` cancel in `src/EstiSketch/main.py`, and hints in `src/EstiSketch/Resources/tool_hints.py`.
  - Added backwards-compatible XML `<Beams>` persistence in `src/EstiSketch/project_io.py`, diagnostics in `src/EstiSketch/bug_report.py`, `ParsedBeam`/`BeamIR` conversion and delta diffing in `src/EstiSketch/scene_ir/{parsed.py,schema.py,solvers.py,builder.py}`, Rust procedural 3D rectangular, cantilever, cased box, and wide-flange steel I-beam meshing in `rust/crates/estisketch_3d_core/src/{scene_ir.rs,engine.rs,materials.rs,mesher.rs,assets.rs}`, and 3D drag/elevation/paint/eyedropper support in `src/EstiSketch/View3D/editor.py` (`tests/test_beams.py`, `tests/test_properties_dock_tabs.py`).

### Bug Fix: Portable Linux AppImage & `.deb` GLIBC Compatibility (2026-12-16)

- [x] **Fixed Linux AppImage `GLIBC_2.38` startup failure on Linux Mint 21.3 / Ubuntu 22.04 and added ELF GLIBC CI verification**:
  - Updated `packaging/build_pyinstaller_appimage.sh` to build both `_native_3d.abi3.so` and the PyInstaller bundle inside an isolated `conda-forge` (`linux-64`) environment pinned to `sysroot_linux-64=2.28` + Python 3.12 + modern GTK4 (`>=4.20.3`), keeping required GLIBC symbols compatible with older LTS distributions (Mint 21.3 / Ubuntu 22.04 `glibc 2.35`), and added host fontconfig fallback plus clean `LD_LIBRARY_PATH` / `_internal/share` handling in `AppRun`.
  - Updated `packaging/estisketch.spec` to filter out host-only core C and GLVND/OpenGL libraries (`libc.so.*`, `libm.so.*`, `libGL.so.*`, `libEGL.so.*`, etc.) and ensure `cryptography` collection.
  - Added `parse_elf_required_glibc()`, `check_elf_max_glibc()`, and forbidden host-library checks to `packaging/qa_packaging.py` (enforcing `GLIBC <= 2.35` in `verify_appimage_artifact()`), plus unit/CI regression tests in `tests/test_packaging_qa.py`.
  - Updated `.github/workflows/release.yml` so `build-appimage` builds with `conda-forge` + `sysroot_linux-64=2.28` and `build-deb` builds on `ubuntu-24.04` (avoiding `GLIBC_2.43` from `ubuntu-latest` / 26.04).
  - Updated `build-snap` in `.github/workflows/release.yml` to run `snapcraft pack --destructive-mode` on `ubuntu-24.04` (matching `base: core24` and avoiding `snapcore/action-build@v1` LXD/apt failures on `ubuntu-latest` / 26.04).

### Stage 3 Feature: Columns / Posts, Edge Arrays & Door Symmetry Constraints (2026-12-16)

- [x] **Added end-to-end 2D/3D Columns / Posts (`square`, `rectangular`, `round`), room-edge auto-spacing arrays, and door-centered symmetry constraints**:
  - Added `Column`, `ColumnConstraint`, `COLUMN_SHAPES`, and `COLUMN_MATERIALS` in `src/EstiSketch/components.py`, plus headless room-edge detection, spacing/count array generation, and bidirectional door/wall/column symmetry solving (supporting straight walls, curved arc walls, and floating doors) in `src/EstiSketch/geometry/columns.py`.
  - Added 2D Cairo column rendering, placement ghosts, edge-array previews, selection/rotation handles, and symmetry constraint overlays in `src/EstiSketch/Canvas/render_columns.py` and `src/EstiSketch/Canvas/canvas_draw.py`.
  - Added interactive placement/array tools, drag/rotation editing, multi-move/group/undo-redo support, context menu actions (`Place Columns Along Edge...`, `Center Columns on Door/Window`, `Remove Symmetry Constraint`), and wall/door/column constraint propagation across `src/EstiSketch/Canvas/{events_column.py,events_selection.py,events_edit.py,canvas_area.py,canvas_events.py,canvas_state.py,canvas_tool.py,canvas_groups.py,multi_move.py,project_reset.py}`.
  - Added `ColumnArrayDialog` (`src/EstiSketch/Dialogs/column_array_dialog.py`), `ColumnPropertiesWidget` (`src/EstiSketch/Dialogs/properties_column.py`), `"column"` tab & filter in `Dialogs/properties_dock.py` and `Dialogs/layers_panel.py`, 48×48 toolbar icons (`src/EstiSketch/Icons/{add_column,add_column_array}.png`), `"structural"` toolbar flyout (`src/EstiSketch/toolbar.py`), shortcuts (`Shift+P`, `Shift+E`), and hints (`src/EstiSketch/Resources/tool_hints.py`).
  - Added XML save/load (`<Columns>`, `<ColumnConstraints>`) with legacy backwards compatibility in `src/EstiSketch/project_io.py`, diagnostics in `src/EstiSketch/bug_report.py`, `ParsedColumn`/`ColumnIR` extraction and diffing in `src/EstiSketch/scene_ir/{parsed.py,schema.py,solvers.py,builder.py}`, procedural 3D shaft + optional base trim/capital meshing and materials in `rust/crates/estisketch_3d_core/src/{scene_ir.rs,engine.rs,materials.rs,mesher.rs}`, and 3D picking/dragging/painting/constraint sync in `src/EstiSketch/View3D/editor.py` (`tests/test_columns.py`, `tests/test_properties_dock_tabs.py`).

### Bug Fix: Windows Add-on Error Reporting & Native Platform Compatibility (2026-12-13)

- [x] **Fixed Windows plugin discovery error loss (`Pending (Restart required)` loop) and added native binary platform validation**: Replaced `err.source.split(":", 1)[0]` with drive-letter-safe `_resolve_error_install_path()` and structured `install_path` on `PluginLoadError`, normalized deduplicated user plugin paths with `os.path.normcase`, and preserved manifest metadata on failed user add-on records in `src/EstiSketch/plugins/manager.py`; added `check_bundle_platform_compatibility()` in `src/EstiSketch/plugins/installer.py` so wrong-OS native bundles (such as a Linux `.abi3.so` archive installed on Windows) are rejected cleanly with an actionable message; updated `src/EstiSketch/Dialogs/addon_manager_dialog.py` to display `PluginManager.load_errors` in the status bar after live reloads (`tests/test_addon_manager.py`).

### Packaging, Platform Support & Release: Native macOS (`.pkg`) Builds, CI & Bump Version to `1.0.3` (2026-12-13)

- [x] **Added native macOS Apple Silicon (`arm64`) and Intel (`x86_64`) build, packaging, runtime support, and CI**:
  - Added `pyo3-build-config` + `rust/crates/estisketch_3d_py/build.rs` so Cargo links the PyO3 `cdylib` cleanly on macOS (`-undefined dynamic_lookup`).
  - Added macOS runtime support in `src/EstiSketch/__init__.py` (`_configure_macos_gtk_runtime()` for Conda GI typelibs, XDG data dirs, and GSettings schemas), `src/EstiSketch/config.py` (`~/Library/Application Support/EstiSketch`), `src/EstiSketch/Dialogs/file_dialogs.py` (native `Gtk.FileDialog`), and `src/EstiSketch/View3D/viewport.py` (macOS OpenGL 3.3 Core error hint).
  - Created `packaging/make_icns.py`, `conda-recipe/build.sh`, and `packaging/build_macos_installer.sh`, and updated `conda-recipe/meta.yaml`, `menu/estisketch-menu.json`, `construct.yaml`, and `pixi.toml` to produce standalone macOS `.pkg` installers with an `EstiSketch.app` launcher bundle and `demo_houses` samples.
  - Extended `packaging/qa_packaging.py` (`--macos`, `--verify-macos`, `--install-test-macos`, `verify_macos_installer()`, manifest audits) and `.github/workflows/release.yml` (`build-macos` matrix on `macos-15` and `macos-15-intel` with login `bash -el {0}` shell and Conda `base/bin` PATH resolution feeding `release-assets/*.pkg`).
  - Updated `site/index.html`, `site/script.js`, `README.md`, and headless unit tests in `tests/test_packaging_qa.py`.
- [x] **Bumped EstiSketch release version to `1.0.3` across code, packaging, docs, and tests**: Updated `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `RELEASE_NOTES.md`, `README.md`, `site/index.html`, `tests/test_basic.py`, `tests/test_stage1_polish.py`, and `tests/test_packaging_qa.py`.

### Bug Fix: Python 3.14 `dataclasses` Module Loading in Release Workflow (2026-12-13)

- [x] **Fixed Python 3.14 `AttributeError` when loading `packaging/qa_packaging.py` in `.github/workflows/release.yml`**: Registered `sys.modules[spec.name] = mod` before `spec.loader.exec_module(mod)` in both inline `/usr/bin/python3 -c` snippets in the `prepare` job so `@dataclass` resolution under Python 3.14 (`from __future__ import annotations`) finds the module in `sys.modules`, and added `test_release_workflow_prepare_python_snippets` in `tests/test_packaging_qa.py`.

### Bug Fix & Release: Windows GTK4 Pro Activation Lockup Fix & Bump Version to `1.0.2` (2026-12-13)

- [x] **Fixed Windows GTK4 modal/focus lockup during Pro add-on installation and activation**: Made `AddonManagerDialog` non-modal (`set_modal(False)`), deferred folder/archive installs out of native `Gtk.FileDialog` finish callbacks via `GLib.idle_add`, tracked a single `AddonManagerDialog` instance in `EstiSketchApp` so live plugin reloads do not re-spawn a modal `WelcomePanel` underneath, and hardened `AddonManagerDialog` and `WelcomePanel` `close-request` teardowns (`set_modal(False)`, `set_transient_for(None)`, and deferred parent focus restoration) (`tests/test_addon_manager.py`, `tests/test_welcome_panel.py`).
- [x] **Bumped EstiSketch release version to `1.0.2` across code, packaging, docs, and tests**: Updated `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `RELEASE_NOTES.md`, `README.md`, `site/index.html`, `tests/test_basic.py`, and `tests/test_stage1_polish.py`.
- [x] **Bundled `cryptography` in Windows Conda/Constructor/Pixi manifests**: Added `cryptography` to `conda-recipe/meta.yaml`, `construct.yaml`, and `pixi.toml` for fallback compatibility with legacy pure-Python Pro add-ons.

### CI: Automated GitHub Actions Release Workflow (2026-12-13)

- [x] **Automated `.github/workflows/release.yml` for version bumps on `main` and manual dispatch**: Added a `prepare` preflight job that resolves `__version__` from `src/EstiSketch/version.py`, validates version consistency and packaging manifests up front, automatically runs the full build and publishes a GitHub Release (and tag) on pushes to `main` touching `src/EstiSketch/version.py` when no matching tag exists yet, enables `publish_release: true` by default on `workflow_dispatch` (with `draft` and optional `tag` inputs), and preserves tag-push triggers (`tests/test_packaging_qa.py`).

### Release: Bump Version to `1.0.1` (2026-12-13)

- [x] **Bumped EstiSketch release version to `1.0.1` across code, packaging, docs, and tests**: Updated `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `RELEASE_NOTES.md`, `README.md`, `site/index.html`, `tests/test_basic.py`, and `tests/test_stage1_polish.py`.

### Website: Dynamic Latest GitHub Release Download Links (`site/`) (2026-12-13)

- [x] **Wired website installer buttons and CLI snippets to the latest GitHub Release**: Updated `site/index.html` fallback URLs to `/releases/latest` with `1.0.0` filenames and added `syncLatestReleaseDownloads()` in `site/script.js` to resolve `.deb`, `.AppImage`, `.flatpak`, `.snap`, and `.exe` direct download URLs and install commands from the GitHub Releases API (with 15-minute `sessionStorage` caching and prerelease/offline fallbacks).

### Stage 2: Product Website, Polar MoR Checkout & Ed25519 License Fulfillment (2026-12-13)

- [x] **Completed product website + Merchant of Record checkout (Polar) wired to Ed25519 license key fulfillment.**

### Packaging: Bundle `examples/demo_houses` Across All Installers (2026-12-13)

- [x] **Bundled `examples/demo_houses` (`.esk`/`.xml`) and excluded `examples/bathroom_remodel` across all installers**: Updated `packaging/build_deb.py`, `packaging/estisketch.spec`, `packaging/build_windows_installer.ps1`, `conda-recipe/bld.bat`, `conda-recipe/meta.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.yml`, and `snap/snapcraft.yaml` so only `examples/demo_houses` is shipped in Linux `.deb`, AppImage, Flatpak, Snap, and Windows `.exe` installers while keeping `examples/bathroom_remodel/` in the repo, and enforced this in `packaging/qa_packaging.py` and `tests/test_packaging_qa.py`.

### Bug Fixes: Shed / Porch Roof Tie-Ins & Range/Stove Cooktop Height Alignment (2026-12-10)

- [x] **Extended shed / porch roofs upslope along their pitch plane to tie into adjacent main roofs**: Added `_intersect_line_with_polygon_2d`, `_intersect_ray_with_polygon_2d`, `_simplify_collinear_polygon_2d`, and `_tie_in_shed_roof_facets` in `src/EstiSketch/scene_ir/solvers.py` and wired them into `solve_project_roofs_3d()`, extending upslope tie-in edges along the exact shed roof plane until they intersect steeper adjacent roof facets (supporting dual porches, partial-width notched tie-ins, and valley kinks while leaving detached sheds and 1st-floor porches under 2nd-story roofs untouched) (`tests/test_shed_roof.py`).
- [x] **Aligned `range_stove` cooktop height with kitchen base cabinets**: Updated `AssetLibrary::instantiate_fixture_parts()` in `rust/crates/estisketch_3d_core/src/assets.rs` to scale bundled `.glb` assets against `entry.native_size_m` rather than total mesh bounds so protruding rear control panels/headboards keep their proportions and the `range_stove` cooktop sits at `36.0"` (`0.9144 m`), and updated `build_scene_ir()` + `_resolve_countertop_mount_elevation_in()` in `src/EstiSketch/scene_ir/builder.py` so countertop-topped fixtures pass total finished height (`height + countertop_thickness = 36.0"`) and drop-in countertop fixtures align flush to the finished countertop top (`tests/test_scene_ir.py`, `assets.rs` unit tests).

### Feature: Static Website & GitHub Pages Deployment (`site/`) (2026-12-08)

- [x] **Added EstiSketch static website and GitHub Actions Pages workflow**: Extracted the static HTML/CSS/JS website and web-optimized assets into `site/` with `site/CNAME` (`estisketch.com`), `site/.nojekyll`, canonical link, and absolute `https://estisketch.com/assets/og-banner.jpg` OpenGraph/Twitter metadata in `site/index.html`, and added `.github/workflows/pages.yml` to deploy `site/` to GitHub Pages on pushes to `main` or manual `workflow_dispatch`.

### CI Fix: Install `elfutils` (`eu-strip`) for Flatpak Build Job (2026-12-08)

- [x] **Fixed GitHub Actions `build-flatpak` `eu-strip` missing binary error**: Added `elfutils` (providing `eu-strip` and `eu-elfcompress`, which `flatpak-builder` lists under `Recommends` and `--no-install-recommends` skipped) to the `build-flatpak` `apt-get install` step in `.github/workflows/release.yml`.

### Feature: Automated Snap Build Job in GitHub Actions Release Workflow (2026-12-08)

- [x] **Added asset-only `build-snap` job to `.github/workflows/release.yml`**: Configured `build-snap` using `snapcore/action-build@v1` after freeing runner disk space, verified and uploaded the `snap-package` artifact, and wired `build-snap` and `release-assets/*.snap` into the `release` job alongside `.deb`, `AppImage`, `Flatpak`, and Windows `.exe` (`tests/test_packaging_qa.py`).

### Maintenance: Filename-Agnostic Sample Discovery Tests & Help Center Guard (2026-12-08)

- [x] **Decoupled tests & Help Center sample buttons from fixed `examples/` filenames**: Guarded `Load Sample Project` buttons in `src/EstiSketch/Dialogs/help_dialog.py` with `find_sample_by_id()` so tutorials skip missing sample buttons gracefully, removed hardcoded sample filenames, counts, and category-order assertions from `tests/test_help_and_samples.py`, and updated `tests/test_demo_houses.py` and `tests/test_bathroom_remodel.py` so individual example folders can be updated, renamed, or emptied without breaking tests.

### Feature: `estisketch.com` Website Links Across App UI (2026-12-08)

- [x] **Added `https://estisketch.com` links for add-on and EstiSketch Pro discovery**: Added `WEBSITE_URL` (`src/EstiSketch/version.py`) and shared `open_external_url()` helper (`src/EstiSketch/Dialogs/url_launcher.py` using `Gtk.UriLauncher` with `Gio.AppInfo`/`webbrowser` fallback), updated `create_about_dialog()` (`src/EstiSketch/Dialogs/about_dialog.py`) to point `website` to `estisketch.com` while preserving the GitHub link under `Source Code` credits, added a `Visit estisketch.com` button to `AddonManagerDialog` (`src/EstiSketch/Dialogs/addon_manager_dialog.py`), added an `EstiSketch Website (estisketch.com)` button under `LEARN & RESOURCES` in `WelcomePanel` (`src/EstiSketch/Dialogs/welcome_panel.py`), and added `Help -> Visit estisketch.com` (`app.open_website`) in `src/EstiSketch/file_menu.py` and `src/EstiSketch/main.py` (`tests/test_stage1_polish.py`, `tests/test_welcome_panel.py`, `tests/test_addon_manager.py`).

### Stage 1 Launch Readiness: Non-Modal 3D HUD Panels, `is_pro_licensed()` Stub & `v1.0.0` Bump (2026-12-08)

- [x] **Fixed 3D viewport HUD menu freeze & stuck highlight**: Replaced the 5 `Gtk.MenuButton` + modal `Gtk.Popover` (`autohide=True`) dropdowns in `Viewport3DWidget` (`src/EstiSketch/View3D/viewport.py`) with non-modal `Gtk.ToggleButton` + in-overlay `Gtk.Frame`/`Gtk.Stack` panels and root-level `CAPTURE` click-outside/`Escape` dismissal (`_dismiss_hud_panel_if_outside`, `_on_root_changed`, `_on_unmap`), preventing GTK4/Wayland nested `Gtk.DropDown` grab deadlocks (`tests/test_view_3d.py`).
- [x] **Stubbed `is_pro_licensed()` entitlement helper**: Added `src/EstiSketch/licensing.py` (`is_pro_licensed(license_key: str | None = None) -> bool` returning `True` during testing ahead of HTTPS verification) and re-exported it on `EstiSketch` (`src/EstiSketch/__init__.py`) (`tests/test_basic.py`).
- [x] **Updated version & credits strings to `1.0.0`**: Bumped `src/EstiSketch/version.py` (`__version__ = "1.0.0"`, `APP_AUTHORS`, `APP_COPYRIGHT`), wired `APP_AUTHORS`/`APP_COPYRIGHT` into `create_about_dialog()` (`src/EstiSketch/Dialogs/about_dialog.py`), synchronized `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, `packaging/flatpak/io.github.andyswings.EstiSketch.metainfo.xml`, `README.md`, and `RELEASE_NOTES.md`, and updated version/credits assertions (`tests/test_basic.py`, `tests/test_packaging_qa.py`, `tests/test_stage1_polish.py`).

### Bug Fixes: Demo Sample Preservation (2026-12-08)

- [x] **Prevented demo house & bathroom remodel reversions and decoupled engine tests**: Deleted `examples/demo_houses/generate_demo_houses.py` and `examples/bathroom_remodel/generate_bathroom_remodel.py`, froze immutable test reference copies under `tests/fixtures/` (`house1_gable_2bed_1_5bath_1200sqft.xml`, `house2_two_story_3bed_2bath_garage_1800sqft.xml`, `house3_l_shape_2bed_2bath_office_1500sqft.xml`, `simple_two_story_colonial.esk`), repointed `tests/test_blender_bridge.py`, `tests/test_scene_ir.py`, `tests/test_opening_cutouts.py`, `tests/test_view_3d_render.py`, `tests/test_snapshot_live_glarea.py`, `tests/test_blender_live_sync.py`, `tests/test_sh3d_roundtrip.py`, and `tests/test_blender_standalone.py` to `tests/fixtures/`, updated `discover_sample_projects()` (`src/EstiSketch/sample_projects.py`) to deduplicate `.esk`/`.xml` pairs by `sample_id` (preferring `.esk`), and rewrote `tests/test_demo_houses.py` and `tests/test_bathroom_remodel.py` as format-agnostic, edit-friendly sample health tests (`tests/test_help_and_samples.py`).

### Feature: Snapcraft Packaging (`core24` + `gnome` Extension) (2026-12-07)

- [x] **Added Snap packaging configuration and `$SNAP` asset fallbacks**: Created `snap/snapcraft.yaml` targeting `base: core24` with the `gnome` extension (`GTK 4`, `gi`, `pycairo`, `mesa-2404`), strict confinement plugs (`opengl`, `home`, `removable-media`, `network`), `rustup/latest/stable` + `packaging/build_native_3d.py` to compile `estisketch_3d_core`/`estisketch_3d_gl`/`estisketch_3d_py`, a portable Python 3.12 virtualenv for `numpy` + `EstiSketch`, `RELEASE_NOTES.md` and `examples/` bundling, and `packaging/estisketch.desktop` icon rewriting to `${SNAP}/meta/gui/icon.png` paired with `snap/gui/icon.png`; added `$SNAP/share/estisketch/...` discovery in `src/EstiSketch/sample_projects.py` and `src/EstiSketch/welcome_content.py`, ignored `*.snap` in `.gitignore`, and extended `packaging/qa_packaging.py` (`check_packaging_manifests`) and `tests/test_packaging_qa.py` (`test_snap_share_fallbacks`).

### Feature: Flatpak Packaging, AppStream Metadata & GitHub Actions Release Job (2026-12-07)

- [x] **Added single-file Flatpak packaging & CI release workflow**: Assigned canonical reverse-DNS app ID `io.github.andyswings.EstiSketch` across `src/EstiSketch/main.py` (`APP_ID`), `packaging/estisketch.desktop`, and `src/EstiSketch/Dialogs/about_dialog.py` (`FLATPAK_ID` fallback icon), added `/app/share/estisketch/...` runtime fallback discovery in `src/EstiSketch/welcome_content.py` and `src/EstiSketch/sample_projects.py`, created `packaging/flatpak/io.github.andyswings.EstiSketch.{yml,desktop,metainfo.xml}` targeting `org.gnome.Platform//50` + `org.freedesktop.Sdk.Extension.rust-stable//25.08` with offline vendored `numpy` + Cargo crate builds, added `packaging/build_flatpak.py` and `build_flatpak/` in `.gitignore`, extended `packaging/qa_packaging.py` (`verify_flatpak_artifact`, `--flatpak`, `--verify-flatpak`, AppStream metainfo validation) and `tests/test_packaging_qa.py`, wired `build-flatpak` and `*.flatpak` release assets into `.github/workflows/release.yml`, and documented Flatpak install/build commands in `README.md`.

### CI Fix: Stage `RELEASE_NOTES.md` in Windows Conda Installer Build (2026-12-07)

- [x] **Fixed GitHub Actions `build-windows` conda build failure**: Added `RELEASE_NOTES.md` to the staged root files in `packaging/build_windows_installer.ps1` so `conda-recipe/bld.bat` can copy it into `%PREFIX%\share\estisketch\RELEASE_NOTES.md`, and updated `check_packaging_manifests()` in `packaging/qa_packaging.py` to assert `RELEASE_NOTES.md` in both `build_windows_installer.ps1` and `conda-recipe/bld.bat`.

### CI Fix: `.deb` Smoke Dependencies & Relative AppImage QA Path Resolution (2026-12-07)

- [x] **Fixed GitHub Actions `build-deb` and `build-appimage` QA failures**: Resolved `deb_path`, `appimage_path`, and `exe_path` to absolute paths in `packaging/qa_packaging.py` (`verify_deb_artifact`, `verify_appimage_artifact`, `verify_windows_installer`) so `--appimage-extract` works with relative paths when `cwd=tmp_path`, added `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-4.0`, `python3-cairo`, `python3-numpy`, and `python3-reportlab` plus `/usr/bin/python3` to `.github/workflows/release.yml` (`build-deb`), and added `test_verify_appimage_resolves_relative_path` in `tests/test_packaging_qa.py`.

### CI Fix: Track Example Projects, Fixture Paths, Plan 13 Clearances & Headless EGL Guard (2026-12-06)

- [x] **Fixed GitHub Actions pytest failures**: Replaced `examples/` in `.gitignore` with `examples/bathroom_remodel/Remodel_Option_7.esk` so bundled demo houses and bathroom remodel samples are tracked in git, regenerated missing `examples/demo_houses/house1_gable_2bed_1_5bath_1200sqft.xml`, updated `tests/test_blender_bridge.py`, `tests/test_scene_ir.py`, `tests/test_view_3d.py`, and `tests/test_cutout_railings_and_dialogs.py` to reference tracked `tests/fixtures/simple_house.xml`, relocated the colliding `end_table` and `bookshelf` in `qa_test_plans/13_simple_two_story_colonial.esk` (and synced `examples/demo_houses/simple_two_story_colonial.esk`), and added a headless EGL unavailability skip guard in `tests/test_snapshot_live_glarea.py`.

### Bug Fix: Symlink-Safe Add-on Uninstallation in Add-on Manager (2026-12-06)

- [x] **Fixed `Uninstall` failing on symlinked user add-ons**: Updated `uninstall_addon()` (`src/EstiSketch/plugins/installer.py`) to detect symlinks inside `plugins_dir` before `.resolve()` and call `.unlink()` directly (removing only the symlink without deleting linked development repositories), and clarified the symlink prompt in `AddonManagerDialog._confirm_uninstall()` (`src/EstiSketch/Dialogs/addon_manager_dialog.py`) (`tests/test_addon_manager.py`).

### Release `0.7.0-beta` Version Bump, Bundled Release Notes & Linux Installers (2026-12-06)

- [x] Bumped release version to `0.7.0-beta` (`0.7.0b0` / `0.7.0~beta`) across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `README.md`, and `tests/test_basic.py`, added a safe `getattr(self, "_is_demo_active", None)` guard in `EstimatorApp._save_settings` (`src/EstiSketch/main.py`), updated `RELEASE_NOTES.md`, bundled `RELEASE_NOTES.md` across `.deb` (`packaging/build_deb.py`), AppImage (`packaging/estisketch.spec`), and Windows Conda (`conda-recipe/bld.bat`) with `packaging/qa_packaging.py` payload checks for `RELEASE_NOTES.md` and `Resources/welcome_banner.jpeg`, and built and smoke-verified `dist/estisketch_0.7.0~beta_amd64.deb` and `dist/EstiSketch-0.7.0-beta-x86_64.AppImage`.

### Feature: Startup Welcome Panel with Dynamic Branding & Reopen Support (2026-12-06)

- [x] **Added splash-matched Startup Welcome Panel**: Created headless `src/EstiSketch/welcome_content.py` (`resolve_splash_image_path`, `resolve_welcome_banner_path`, `resolve_branding`, `compute_welcome_panel_geometry`, `load_release_info`, `filter_existing_recent_files`, `collect_welcome_templates`), added `WelcomeTemplateSpec` / `PluginContext.register_welcome_template` and `BrandingSpec.welcome_banner_path` (`src/EstiSketch/plugins/{api.py,__init__.py}`), added `VIDEO_TUTORIALS_URL` (`src/EstiSketch/version.py`) and `SHOW_WELCOME_PANEL` setting (`src/EstiSketch/config.py`, `src/EstiSketch/settings_schema.py`), built responsive/scrollable `WelcomePanel` (`src/EstiSketch/Dialogs/welcome_panel.py`) with unobstructed widescreen Free/Pro banners (`src/EstiSketch/Resources/welcome_banner.jpeg`), slim release info bar, New/Open/Import/Recent/Templates/Tutorials/Release Notes/About actions, and startup toggle, wired startup presentation, `Help -> Welcome Panel` (`src/EstiSketch/file_menu.py`, `src/EstiSketch/Dialogs/help_dialog.py`), and live add-on branding synchronization (`src/EstiSketch/main.py`) (`tests/test_welcome_panel.py`).

### Known Bugs & UX Fixes: Room Cursor Line, Overlapping Wall Cutouts, Unified 2D Toolbar & Compact 3D HUD (2026-12-06)

- [x] **Eliminated stray Cairo line between room label and cursor**: Added `cr.new_path()` cleanup in `draw_room_tags()` (`src/EstiSketch/Canvas/wall_room_renderer.py`) and `draw_snap_indicator()` (`src/EstiSketch/Canvas/canvas_draw.py`) so Cairo's `show_text()` current point cannot bridge to snap arcs (`tests/test_room_tags_and_summary.py`).
- [x] **Fixed opaque windows & blocked doors across overlapping/duplicate parallel walls**: Added `find_parallel_overlapping_wall_cuts()` to `resolve_opening_chain_placement()` (`src/EstiSketch/scene_ir/solvers.py`), disambiguated colliding `WallIR.id`s via `(set_index, wall_index)` keys in `src/EstiSketch/scene_ir/builder.py`, and ensured Blender boolean cutters generate span cutters for parallel-offset neighbor walls in `src/EstiSketch/blender_bridge/estisketch_to_hb5.py` (`tests/test_blender_bridge.py`, `tests/test_opening_cutouts.py`).
- [x] **Removed 2D workbenches in favor of a unified grouped toolbar**: Replaced the `TOOLSETS` dropdown in `src/EstiSketch/toolbar.py` and `src/EstiSketch/main.py` with direct core tools and 4 compact linked split/flyout menus (Interior & Cabinets, Roof, Annotate, Shapes) so every tool remains visible and reachable without workbench mode switching (`tests/test_addon_manager.py`).
- [x] **Organized the 3D viewport HUD bar into compact category popovers**: Grouped `View3D/viewport.py`'s top overlay bar into `Select/Orbit/Paint/Walk` + `Brush`, `Camera ▾`, `Floors ▾`, `Display ▾`, and `Export ▾` popovers so controls never overflow narrow viewports (`tests/test_cutout_railings_and_dialogs.py`).

### Feature: Automated Promo Demo Studio Plugin (`estisketch-demo-studio` & `--demo-replay`) (2026-12-05)

- [x] **Extracted Automated Promo Demo into standalone plugin repo `estisketch-demo-studio` with floating GUI & speed controls**: Moved the 3-act choreography engine out of core into `/home/andrew/Documents/Python_Projects/estisketch-demo-studio` (`replay.py`, `studio_window.py`, `plugin.py`) with a floating GTK4 Demo Studio controller window (plan picker/browser, Play/Pause/Restart/Stop, jump-to-Act 1/2/3, live `0.25×`–`4.0×` speed slider & presets, per-act target durations, Clean Capture Mode, and copyable timestamp breakdown), symlinked into `~/.config/estisketch/plugins/estisketch_demo_studio`. Core EstiSketch retains minimal hooks in `src/EstiSketch/main.py` (`parse_cli_args`, `--demo-replay`, `_demo_studio_launcher`), `src/EstiSketch/Canvas/canvas_draw.py` (`_demo_overlay_draw`), `src/EstiSketch/Canvas/compass.py` (`cr.new_path()` path hygiene fix), and `src/EstiSketch/View3D/viewport.py` (`tests/test_demo_hooks.py`, `estisketch-demo-studio/tests/test_demo_studio.py`).

### Bug Fix: Hamburger Menu "Exit" Action Does Nothing (2026-12-05)

- [x] **Fixed hamburger menu `Exit` failing to close EstiSketch**: `EstimatorApp.on_exit` (`src/EstiSketch/main.py`) previously called `self.window.emit("close-request")`, which in GTK4 invokes signal handlers without closing the window when the handler returns `False`. Switched to `win.close()` (with fallback to `self.quit()` when no window exists) so `on_close_request` runs and closes/shuts down cleanly (`tests/test_stage1_polish.py`).

### Host Print/Plan Hooks & Dynamic Plugin Branding API (2026-12-05)

- [x] **Extracted Free print helpers & host `apply_external_plan` / `print_handlers` plugin hooks**: Extracted shared Free helpers `src/EstiSketch/Canvas/stroke_utils.py` (`resolve_stroke_width`) and `src/EstiSketch/Canvas/export_bounds.py` (`Bounds`, `_print_state`, `content_bounds`), added fit-to-page PyCairo/GTK4 `src/EstiSketch/basic_print.py` (`export_basic_pdf`, `run_basic_print`, `show_basic_print_dialog`) in EstiSketch Free, removed `reportlab` from `pyproject.toml`, and added `print_handlers` and `apply_external_plan` host hooks (`tests/test_basic_print.py`).
- [x] **Dynamic Pro/Free splash, app icon & window title branding**: Added `BrandingSpec`, `PluginContext.register_branding` / `active_branding()`, and `discover_startup_branding()` in `src/EstiSketch/plugins/{api.py, manager.py}` plus `Dialogs/splash_screen.py` and `main.py` (`_apply_app_branding`, `_base_app_title`), ensuring disabling or uninstalling a branded add-on reverts splash, icon, and title cleanly back to Free EstiSketch (`tests/test_splash_screen.py`).

### Bug Fix: Gable End Triangle Walls & Rim Bands Inherit Wall Colour/Finish (2026-12-05)

- [x] **Gable end triangles & rim bands now match host wall finishes and colours**: Propagated host wall `left_finish`/`right_finish`/`left_color`/`right_color`/`exterior_finish` through `SolvedGableInfill` (`src/EstiSketch/scene_ir/parsed.py`, `solvers.py`) into `GableInfillIR` & `RimBandIR` (`src/EstiSketch/scene_ir/schema.py`, `builder.py`, `rust/crates/estisketch_3d_core/src/scene_ir.rs`), updated Rust `mesher.rs` (`emit_roof_meshes`, `emit_rim_band_mesh`) to shade gable exterior/interior faces and rim bands with their host wall's finish and RGB tint, and updated `src/EstiSketch/blender_bridge/estisketch_to_hb5.py` to pass gable wall colours (`tests/test_wall_finishes.py`) (2026-12-05).

### Bug Fix: Object Browser Placement Missing on Certain Plans (2026-12-05)

- [x] **Fixed Object/Fixture Browser placement appearing to do nothing on multi-level & stale-layer plans**: `open_project()` (`src/EstiSketch/project_io.py`) restored `active_layer_id` even when it belonged to another level (e.g., `house2_two_story_3bed_2bath_garage_1800sqft.xml` had Level 1 active with Level 2's layer active), so the ghost preview drew at the cursor while clicked objects landed on the hidden off-level layer. Validated `active_level_id`/`active_layer_id` on load, improved `CanvasArea._ensure_valid_active_layer()` (`src/EstiSketch/Canvas/canvas_area.py`) to prefer visible unlocked layers on the active level, guarded creation clicks against off-level/hidden layers and cleared stale `_compass_click_consumed` flags (`src/EstiSketch/Canvas/canvas_events.py`), auto-switched away from hidden active layers in `LayersPanel.on_visibility_toggled` (`src/EstiSketch/Dialogs/layers_panel.py`), and fixed `on_btn_toggled` re-entrancy (`src/EstiSketch/main.py`) (`tests/test_fixtures_and_cabinetry.py`).

### Blender Bridge: sRGB-Linear glTF Export & Procedural Materials (2026-12-05)

- [x] **Fixed washed-out flat-white Blender exports & renders**: Converted `MaterialDef.base_color` from display-referred sRGB to linear light in glTF `baseColorFactor` (and inverse linear→sRGB on glTF asset import) while preserving `estisketch_style`, `estisketch_pattern_scale`, `estisketch_pattern_rotation_deg`, and `estisketch_base_color_srgb` in glTF material `extras` (`rust/crates/estisketch_3d_core/src/{mesh.rs,glb_export.rs,assets.rs}`).
- [x] **Procedural Blender shader reconstruction**: Added `src/EstiSketch/blender_bridge/blender_materials.py` (`upgrade_materials`) to rebuild node-based brick, siding, shingle, wood/vinyl plank, herringbone/chevron, tile, stone, concrete, carpet, and glass shaders from glTF `extras`, wired it into `estisketch_to_blender.py` and `blender_sync.py`, and switched interactive Blender viewports to `MATERIAL` shading (`tests/test_blender_materials.py`, `tests/test_blender_standalone.py`).

### Bug Fixes: Blank 3D Snapshot and Premature Corner Snapping (2026-12-04)

- [x] **3D Snapshot produced a blank PNG**: `render_offscreen` (`rust/crates/estisketch_3d_gl/src/offscreen.rs`) called `init_gl()` on the live renderer, which deleted the `Gtk.GLArea` context's GPU objects from the temporary EGL context (clobbering the offscreen FBO, so the first snapshot after the 3D view was shown came out fully transparent) and then left the thread without a current GL context (later aborting on window destroy). It now sets aside the live GPU state and restores it, and saves/restores the previously current EGL context, display, surfaces, and bound API (`tests/test_snapshot_live_glarea.py`) (2026-12-04).
- [x] **Objects snapped into corners too early**: Corner snapping in `snap_fixture_to_walls` (`src/EstiSketch/fixtures_catalog.py`) triggered whenever the cursor was within roughly 30–50" of an inside corner. It now only snaps when the cursor is within `_CORNER_SNAP_TOLERANCE_IN` (8") of the fixture's corner-flush position along the wall, so cabinets can be placed freely near corners (`tests/test_fixtures_and_cabinetry.py`) (2026-12-04).

### Stage 1 UX & Plugin Features: Header Menu Reorganization, Add-on Manager, Startup Splash Screen, and Wall Hover Measurements (2026-12-04)

- [x] **Header Menu Reorganization (`File` · `Tools` · `☰`)**: Split the single hamburger menu into dedicated `File` (with `Import ▸` and `Export ▸` submenus plus top-level Print) and `Tools` menus on the left alongside the centered `2D | Split | 3D` view switcher, with a right-side `☰` application menu (`Add-on Manager...`, `Settings`, `Help Center`, `Report a Bug...`, `About EstiSketch`, `Exit`) in `src/EstiSketch/file_menu.py` (`create_header_menus`, `refresh_header_menus`) and `src/EstiSketch/main.py`, preserving hot-reloadable plugin menu hooks (`tests/test_addon_manager.py`, `tests/test_plugin_host.py`, `tests/test_stage1_polish.py`) (2026-12-04).
- [x] **Add-on / Plugin Manager (with live hot-reload)**: Added headless `src/EstiSketch/plugins/installer.py` supporting local folder (`pyproject.toml` `[project.entry-points."estisketch.plugins"]`, `__init__.py` packages, `.py` files), archive (`.zip`, `.whl` with `.dist-info/entry_points.txt`, `.tar.gz`/`.tgz` with path-traversal protection), direct HTTP(S) URL download, and JSON catalog browsing (`ADDON_REGISTRY_URL`). Upgraded `src/EstiSketch/plugins/manager.py` with entry-point bundle discovery, `DISABLED_PLUGINS` filtering, `PluginRecord` status, and `reload_all()` module purging (`unregister()` + pure-Python `sys.modules` eviction). Added live `refresh_file_menu()` (`src/EstiSketch/file_menu.py`), hot-swappable plugin toolbar container (`src/EstiSketch/toolbar.py`), `EstimatorApp.reload_plugins()` (`src/EstiSketch/main.py`), and GTK4 `AddonManagerDialog` (`src/EstiSketch/Dialogs/addon_manager_dialog.py`) so enabling, disabling, installing, and uninstalling pure-Python add-ons apply immediately without restarting (`tests/test_addon_manager.py`) (2026-12-04).
- [x] **Startup Splash Screen**: Optimized & moved splash image from `Icons/EstiSketch_Splash.jpeg` to `src/EstiSketch/Resources/splash.jpeg` (`960x716`, ~152 KB) and added `Resources/*.jpeg` to `pyproject.toml`. Created `SplashScreen` (`src/EstiSketch/Dialogs/splash_screen.py`) showing image, app name, `v{__version__}`, `APP_DESCRIPTION`, status text, and live `Gtk.ProgressBar`; added `SHOW_SPLASH_SCREEN` setting (`config.py`, `settings_schema.py`); and converted `EstimatorApp.do_activate` (`src/EstiSketch/main.py`) to step through initialization stages with live progress updates (`tests/test_splash_screen.py`) (2026-12-04).
- [x] **Wall drawing pre-click hover measurements**: Created headless `src/EstiSketch/geometry/wall_hover_measure.py` (`compute_wall_hover_measurements`) to measure clear space along a hovered host wall (and collinear split wall chains) from both proposed wall edges (`±new_wall_width/2`) to each side's nearest intersecting wall near face or open wall end. Wired hover computation/clearing across `CanvasArea` (`canvas_area.py`, `project_reset.py`, `canvas_tool.py`, `events_wall.py`, `canvas_events.py`) and rendered the proposed wall thickness notch with dual upright dimension pills in `src/EstiSketch/Canvas/canvas_draw.py::draw_wall_hover_measurements` (`tests/test_wall_hover_measure.py`) (2026-12-04).

### Blender Bridge: Preserve Object Rotations Across Standalone & Live Sync (2026-12-04)

- [x] Fixed Open in Blender resetting rotated fixtures and custom assets to 0° default orientation: Blender's glTF importer leaves imported objects in `rotation_mode = "QUATERNION"`, so setting `obj.rotation_euler` without switching `obj.rotation_mode = "XYZ"` caused Blender to ignore the Euler rotation (`src/EstiSketch/blender_bridge/estisketch_to_blender.py`, `src/EstiSketch/blender_bridge/blender_live_sync.py`). Also added rotation-mode-aware Z-angle extraction in `blender_live_sync.py` and `src/EstiSketch/blender_bridge/estisketch_sync_addon.py` and verified rotated fixtures in real `blender -b --factory-startup` (`tests/test_blender_standalone.py`, `tests/test_blender_live_sync.py`) (2026-12-04).

### Bug Fixes: Objects Scroll Jump, Group Immutability & Scaling, and `.xml` to `.esk` Auto-Conversion (2026-12-04)

- [x] **Objects list scroll preservation**: Synced selection checkboxes in place in `src/EstiSketch/Dialogs/layers_panel.py` (`sync_selection_checkboxes`) and preserved `obj_scroll` vertical adjustment across list rebuilds so toggling an object checkbox no longer jumps to the top (`tests/test_layers_panel_ux.py`) (2026-12-04).
- [x] **Group immutability & whole-group transforms**: Added whole-group scaling (`scale_group` / `scale_object`, interactive corner handles in `canvas_draw.py` / `canvas_events.py` / `events_edit.py`, and scale dialog/menu), added `GroupPropertiesWidget` (`Move`, `Rotate`, `Scale`, `Lock`, `Ungroup`, `Delete`) in `src/EstiSketch/Dialogs/properties_dock.py`, and blocked individual editing/deletion/handle-dragging of grouped pieces across 2D canvas, `LayersPanel`, `PropertiesDock`, and `src/EstiSketch/View3D/editor.py` until ungrouped (`tests/test_object_list_and_groups.py`, `tests/test_view_3d_editing.py`) (2026-12-04).
- [x] **Automatic `.xml` to `.esk` conversion on save**: Added `esk_archive.resolve_auto_upgrade_save_path` (`src/EstiSketch/esk_archive.py`) and wired `EstimatorApp._save_current_filepath` (`src/EstiSketch/main.py`) into Save and Save & Close so saving an opened legacy `.xml` project automatically writes and switches to `<stem>.esk` while leaving the original `.xml` intact (`tests/test_esk_archive.py`) (2026-12-04).

### Lighting & Exhaust Fan Native Symbols, 3D Models & Bathroom Remodel Update (2026-12-04)

- [x] Added 5 native lighting and ventilation `Fixture` symbols (`recessed_light`, `recessed_light_wet`, `ceiling_light`, `wall_sconce`, `exhaust_fan`) under the new `lighting_ventilation` category and `"ceiling"` mount surface (`src/EstiSketch/fixtures_catalog.py`, `src/EstiSketch/components.py`, `src/EstiSketch/Canvas/events_fixture.py`, `src/EstiSketch/sh3d_importer.py`), with 2D AIA Cairo symbols (`src/EstiSketch/Canvas/render_fixtures.py`), multi-part 3D procedural models with `is_roof_or_ceiling` Dollhouse auto-hide flags (`rust/crates/estisketch_3d_core/src/{materials,fixtures,mesher}.rs`, staged `src/EstiSketch/_native_3d.abi3.so`), and Blender bridge meshes (`src/EstiSketch/blender_bridge/estisketch_to_hb5.py`) (2026-12-04).
- [x] Replaced all legacy polyline/circle electrical & ventilation drawings across all 7 `examples/bathroom_remodel/*.xml` projects via `examples/bathroom_remodel/generate_bathroom_remodel.py` and expanded regression coverage in `tests/test_bathroom_remodel.py`, `tests/test_fixtures_and_cabinetry.py`, and `tests/test_scene_ir.py` (2026-12-04).

### Bathroom Remodel Sample Projects: Native Objects & `00` Shower Rotation Fix (2026-12-04)

- [x] Migrated all 7 `examples/bathroom_remodel/*.xml` sample projects (`00_existing_bathroom.xml` through `06_option6_bc_vanity_cde_shower.xml`) from legacy raw polyline/circle/arc fixture drawings to native `Fixture` objects (`vanity_double`, `bathtub`, `shower_square`, `toilet`, `tall_pantry`, `base_drawer_cabinet`, `base_cabinet`) with concrete-slab surface resolution (`base_elevation=4.0"`), modern `tile_12` floor patterns, and wall finish/baseboard attributes via a reproducible generator `examples/bathroom_remodel/generate_bathroom_remodel.py` (2026-12-04).
- [x] Fixed the 90°-rotated `32" x 42"` shower in `examples/bathroom_remodel/00_existing_bathroom.xml` (`rotation=90.0`, `width=42.0`, `depth=32.0` spanning `x=[136.0, 168.0], y=[66.0, 108.0]` inside the SE alcove, with matching north alcove stub wall `(136.0, 63.0) -> (170.25, 63.0)` and wet-rated ceiling light) and shifted `05_option5_de_vanity_bcd_shower.xml`'s privacy half-wall `2.25"` west (`x=105.75`) so the 60" South vanity sits with zero wall penetration; added regression coverage in `tests/test_bathroom_remodel.py` (2026-12-04).

### Security: Upgrade `pyo3` to `0.29.3` (2026-12-04)

- [x] Upgraded `pyo3` from `0.24` (`0.24.2`) to `0.29` (`0.29.3`) in `rust/crates/estisketch_3d_py/Cargo.toml` and `rust/Cargo.lock`, updated the Rust MSRV to `>=1.83.0` in `pixi.toml`, and rebuilt `src/EstiSketch/_native_3d.abi3.so` via `packaging/build_native_3d.py` to resolve `RUSTSEC-2026-0177` / `GHSA-chgr-c6px-7xpp` (`PyCFunction::new_closure` missing `Sync` bound) and `RUSTSEC-2026-0176` (2026-12-04).

### Open-Core Plugin Host API (2026-12-02)

- [x] Built the headless Open-Core Plugin Host API (`src/EstiSketch/plugins/api.py`, `manager.py`, `__init__.py`) with `estisketch.plugins` entry-point and user plugin folder discovery, plugin registration hooks in `toolbar.py`, `file_menu.py`, `Dialogs/settings_ui.py`, and `main.py`, and non-destructive `<TakeoffState>`, `<PluginExtensions>`, and `.esk` `extensions/<plugin_id>/` round-trip passthrough (`Canvas/canvas_area.py`, `Canvas/project_reset.py`, `project_io.py`, `esk_archive.py`), plus extracted `format_ft_in` into `src/EstiSketch/measurement_utils.py` (`Dialogs/properties_dock.py`) and added regression suites in `tests/test_plugin_host.py` (2026-12-02).

### Release `0.6.0-beta` Version Bump & Linux Installers (2026-12-02)

- [x] Bumped release version to `0.6.0-beta` (`0.6.0b0` / `0.6.0~beta`) across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `README.md`, and `tests/test_basic.py`, verified packaging preflight checks (`version_consistency`, `packaging_manifests`, `rust_fmt`, `rust_clippy`, `rust_test`, `build_native_3d`, `flake8`), updated `RELEASE_NOTES.md` for `0.5.0-beta` and `0.6.0-beta`, and built and smoke-verified `dist/estisketch_0.6.0~beta_amd64.deb` and `dist/EstiSketch-0.6.0-beta-x86_64.AppImage` via `packaging/qa_packaging.py` (2026-12-02).

### 2D/3D Usability, Floor Patterns, Double Bi-Fold Doors & Stacked Selection (2026-12-02)

- [x] Fixed unmitered 2D wall corners across disconnected `wall_sets`, reversed wall orientations, closing corners interrupted by mid-loop wall thickness/opacity changes, and small endpoint drift (`collect_wall_corner_joins()` and generalized `wall_join_polygon()` in `src/EstiSketch/geometry/wall_joins.py`, unified `_stroke_wall_chain()` + corner join fills in `src/EstiSketch/Canvas/wall_room_renderer.py`, and closing-endpoint snap in `CanvasWallMixin.apply_wall_length()` in `src/EstiSketch/Canvas/events_wall.py`), with headless Cairo pixel regression tests in `tests/test_wall_mitering_2d.py` (2026-12-02).
- [x] Added single-pitch shed roof drawing capability for porch floors and wall loops: added `src/EstiSketch/geometry/shed_roof.py` (abutment detection with 0-inch tie-in overhang, default slope orientation away from house walls, per-edge overhang offsetting, and 2D slope arrows), `CanvasRoofEventsMixin.generate_shed_roof_from_room()` / `rotate_shed_roof_direction()` / `flip_shed_roof_direction()` / `validate_roof_configuration()` `"shed"` mode (`src/EstiSketch/Canvas/events_roof.py`), shed branch in `solve_and_clean_roof()` (`src/EstiSketch/Canvas/roof_solver.py`), 2D slope arrow rendering (`src/EstiSketch/Canvas/canvas_draw.py`), right-click menu & Properties Dock shed controls (`src/EstiSketch/Canvas/events_selection.py`, `src/EstiSketch/Dialogs/properties_dock.py`), open `"none"` porch ceiling support (`src/EstiSketch/scene_ir/{parsed,solvers,builder}.py`, `src/EstiSketch/blender_bridge/estisketch_to_hb5.py`), and XML persistence (`src/EstiSketch/roof_components.py`, `src/EstiSketch/project_io.py`) with regression coverage in `tests/test_shed_roof.py` (2026-12-02).
- [x] Fixed double bi-fold door 2D rendering: replaced `"double_bi-fold"` / `"door_frame"` with `"double bi-fold"` / `"frame"` in `src/EstiSketch/Resources/window_door_sizes.json`, normalized `door_type` variants in `src/EstiSketch/Canvas/door_window_renderer.py`, and normalized legacy underscore names in `src/EstiSketch/Dialogs/properties_dock.py` (2026-12-02).
- [x] Improved stairwell cutout guardrail usability and reliability: defaulted newly drawn stairs to `has_opening_railing=True` (`src/EstiSketch/Canvas/events_stair.py`), auto-linked unlinked lower-level stairs when a new upper level is added (`CanvasArea.add_level` in `src/EstiSketch/Canvas/canvas_area.py`), added a railing height spinbutton and hole sync to `StairPropertiesWidget` (`src/EstiSketch/Dialogs/properties_stair.py`), and added right-click guardrail toggles for stairs and floor openings (`src/EstiSketch/Canvas/events_selection.py`) (2026-12-02).
- [x] Fixed 2D and 3D floor pattern rendering across all 15 `FLOOR_PATTERNS`: extended `MaterialStyle` (`rust/crates/estisketch_3d_core/src/mesh.rs`), mapped every pattern cleanly including `"none"` -> `Solid` and distinct `tile_12`/`tile_18`/`tile_24` scales (`rust/crates/estisketch_3d_core/src/materials.rs`), implemented GLSL procedural patterns for herringbone, chevron, 1/2 & 1/3 offset tile, hexagon, basketweave, plush/Berber carpet, and wide LVP plank (`rust/crates/estisketch_3d_gl/src/shaders.rs`), and improved 2D low-zoom stipple legibility and edge joint strokes (`src/EstiSketch/Canvas/floor_patterns.py`) (2026-12-02).
- [x] Prioritized selected room and floor-opening vertex handles over surrounding walls in `_handle_pointer_click` (`src/EstiSketch/Canvas/events_selection.py`) and kept sibling vertex handles visible when editing a single room corner (`src/EstiSketch/Canvas/canvas_draw.py`) (2026-12-02).
- [x] Added an immediate scaled top-down `Layout Preview` Cairo widget and live canvas ghost synchronization to `KitchenLayoutDialog` (`src/EstiSketch/Dialogs/fixture_browser.py`, `refresh_kitchen_layout_preview()` in `src/EstiSketch/Canvas/events_fixture.py`) so preset and parameter changes display immediately (2026-12-02).
- [x] Smoothed click-then-drag object movement: registered `drag_gesture` before `click_gesture` (`src/EstiSketch/Canvas/canvas_area.py`), added event-token press deduplication + `on_click_pressed` fallback in `on_drag_begin`, removed premature gesture claiming before crossing `DRAG_THRESHOLD_PX` (`Canvas/canvas_events.py`, `Canvas/events_selection.py`, `Canvas/events_edit.py`), and skipped spurious undo snapshots on sub-threshold clicks (2026-12-02).
- [x] Added an SH3D-style right-click `Select Object ▸` submenu for stacked/overlapping items (`get_selectable_items_at_point()`, `_format_selectable_item_label()`, `show_select_object_submenu()`, and shared `_hit_test_stair_at_point()` unified with Tab-cycling in `src/EstiSketch/Canvas/events_selection.py`) (2026-12-02).
- [x] Fixed `Ctrl+S` (and other `Ctrl`/`Meta`/`Super` shortcuts) in the 3D viewport by propagating modifier shortcuts out of `Viewport3DWidget._on_key_pressed()` (`src/EstiSketch/View3D/viewport.py`) with regression coverage in `tests/test_ui_usability_fixes.py` (2026-12-02).
- [x] Fixed two-finger zoom in/out across 2D and 3D views: enabled `Gtk.EventControllerScrollFlags.VERTICAL` on `CanvasArea` and clamped zoom in `adjust_zoom` (`src/EstiSketch/Canvas/canvas_area.py`), replaced removed GTK3 `get_pointer()` with pointer/pinch-center tracking, tracked cumulative `Gtk.GestureZoom` scales cleanly via `begin`/`scale-changed`/`end`, and normalized `Gdk.ScrollUnit.SURFACE` touchpad scroll deltas (`src/EstiSketch/Canvas/utils.py`, `src/EstiSketch/Canvas/canvas_events.py`), plus added `Gtk.GestureZoom` pinch-to-zoom and surface scroll normalization to `Viewport3DWidget` (`src/EstiSketch/View3D/viewport.py`) with regression coverage in `tests/test_zoom_gestures.py` (2026-12-02).

### Stage 1 Pre-Launch Polish: Descriptions, Ground-Floor Footers, Window Title & Version UI (2026-12-02)

- [x] Updated application descriptions across `src/EstiSketch/version.py` (`APP_DESCRIPTION`), `pyproject.toml`, `packaging/build_deb.py`, `packaging/estisketch.desktop`, `conda-recipe/meta.yaml`, `menu/estisketch-menu.json`, and `README.md` to highlight 2D/3D architectural drafting, real-time 3D visualization, material takeoffs, and scaled construction prints (2026-12-02).
- [x] Restricted wall footers to the ground-floor level only: added `is_ground_floor_level()` and `is_layer_on_ground_floor()` in `src/EstiSketch/components.py`, filtered 2D footer rendering (`Canvas/wall_room_renderer.py`), 3D SceneIR (`scene_ir/builder.py`), and Blender export (`blender_bridge/estisketch_to_hb5.py`), gated interactive editing/paste (`Canvas/events_selection.py`, `Dialogs/properties_dock.py`, `Canvas/canvas_area.py`), and regenerated the multi-story QA plans (`qa_test_plans/builder_helpers.py`, `qa_test_plans/plans_complex.py`) (2026-12-02).
- [x] Displayed the active project name alongside the application name (with `*` dirty indicator) in the main window title bar via `format_window_title()` and `_update_window_title()` across open/save/new/sample/generator/SH3D/recovery flows (`src/EstiSketch/main.py`) (2026-12-02).
- [x] Exposed the running EstiSketch version in the UI via a new GTK4 About dialog (`src/EstiSketch/Dialogs/about_dialog.py`, `About EstiSketch` in `src/EstiSketch/file_menu.py`), a status-bar `v{__version__}` label (`src/EstiSketch/main.py`), and the Help Center title bar and `About...` footer button (`src/EstiSketch/Dialogs/help_dialog.py`), with regression coverage in `tests/test_stage1_polish.py` and `tests/test_qa_plans.py` (2026-12-02).

### Windows OpenGL 3.3 WGL Loader Fix & `0.5.0-beta` Windows Installer (2026-12-01)

- [x] Fixed Windows `wglGetProcAddress` sentinel-pointer handling (`0..=3`, `usize::MAX`) in `rust/crates/estisketch_3d_gl/src/loader.rs` (with unit test) and gated Linux-only imports in `rust/crates/estisketch_3d_gl/src/offscreen.rs`; configured `Gtk.GLArea` desktop GL (`Gdk.GLAPI.GL`) and Windows OpenGL fallback guidance in `src/EstiSketch/View3D/viewport.py`; verified live GTK4 + `NativeSceneSession` 3D rendering on Windows 11 via OpenGL-on-D3D12 (`OpenGL 4.6 Core`).
- [x] Removed `examples/` bundling and sample-count assertions from `conda-recipe/bld.bat`, `conda-recipe/meta.yaml`, `packaging/build_windows_installer.ps1`, `packaging/build_deb.py`, `packaging/estisketch.spec`, and `packaging/qa_packaging.py`; updated `packaging/build_native_3d.py` to support `CARGO_BUILD_TARGET` target-triple output directories for conda-build; built and silent-install verified `dist/EstiSketch-0.5.0-beta-Windows-x86_64.exe` (245.77 MB) via `pixi` + MSVC Build Tools (`packaging/qa_packaging.py --verify-windows ... --silent-install-windows`) (2026-12-01).

### Release Versioning Policy & `0.5.0-beta` Prep (2026-12-01)

- [x] Updated `AGENTS.md` to bump versions once per release rather than per platform installer build, synchronized version metadata to `0.5.0-beta` (`0.5.0b0`) across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `README.md`, and `tests/test_basic.py`, and built/verified Linux `.deb` (`estisketch_0.5.0~beta_amd64.deb`) and AppImage (`EstiSketch-0.5.0-beta-x86_64.AppImage`) installers via `packaging/qa_packaging.py` (2026-12-01).

### File Chooser Double-Click, Floor Cutout Guardrails & 3D Roof Reload Fix (2026-11-30)

- [x] Resolved three UX, safety-railing, and 3D viewport reload issues:
  - `src/EstiSketch/Dialogs/file_dialogs.py` & `src/EstiSketch/main.py`: added `open_file_dialog()` (`Gtk.FileChooserDialog` on Linux with `ResponseType.ACCEPT` default and `ColumnView`/`GridView` `activate` double-click opening for regular files while preserving directory navigation and Win32 `Gtk.FileDialog`).
  - Floor & stair cutout guardrails: added optional `has_railing` / `rail_height` on `FloorOpening` and `has_opening_railing` on `Stair` (`components.py`, `project_io.py`, `scene_ir/parsed.py`, `Dialogs/properties_dock.py`, `Dialogs/properties_stair.py`), implemented `compute_stair_top_exit_zone()` and `compute_cutout_railing_segments()` in `src/EstiSketch/scene_ir/solvers.py` to keep walled edges and upper-level stair arrival landings open for ingress/egress, and rendered them in 2D (`Canvas/wall_room_renderer.py`), SceneIR + native 3D (`RoomIR.guardrail_paths_m`, `rust/crates/estisketch_3d_core/src/mesher.rs`), and Blender (`blender_bridge/estisketch_to_hb5.py`).
  - 3D roof visibility across project reloads: adjusted `Camera3D::default()` and `CameraPreset::Iso` pitch to `0.48` rad (`!is_looking_down()`), cleared stale `dollhouse_level_id` in `Native3DSession.load_scene()`, added `Viewport3DWidget.reset_for_new_project()` across project reset/load paths (`View3D/viewport.py`, `main.py`), rebuilt `src/EstiSketch/_native_3d.abi3.so`, and added regression tests in `tests/test_cutout_railings_and_dialogs.py`.

### 3D Winder Treads, Conical Roof Tie-In & Spiral Stair Sweep/Center Fix (2026-11-30)

- [x] Fixed 3D stair and roof geometry reported against QA Plans 17, 18, and 19:
  - `rust/crates/estisketch_3d_core/src/mesher.rs`: replaced the flat landing box on L-shaped winder stairs with `winder_count` pie-shaped wedge prisms (`_winder_tread_polys_local` math) and fixed the `rb` / `td2` Flight 1 & Flight 2 step offset so upper treads align flush with upper railings on both left and right turns (Plan 17); reversed the 3D spiral stair angular sweep direction to match Y-up railings and added the center structural pole (Plan 19).
  - `src/EstiSketch/scene_ir/solvers.py`: fixed `compute_hb5_stair_transform` so spiral stairs use the center pole directly without a half-width shift; added `solve_project_roofs_3d()` & `_tie_in_conical_roof_facets()` (wired into `scene_ir/builder.py` and `blender_bridge/estisketch_to_hb5.py`) so partial-arc conical roofs whose apex rises above an adjacent roof extend along their complementary back arc to meet the lower roof planes seamlessly without leaving top-down openings (Plan 18), while leaving lower inset sunroom cones under taller gables unchanged (Plan 11).
  - Rebuilt and staged `src/EstiSketch/_native_3d.abi3.so` via `python3 packaging/build_native_3d.py`, added Rust regression tests in `rust/crates/estisketch_3d_core/src/mesher.rs`, and added SceneIR/Plan 17/18/19 tests in `tests/test_scene_ir.py`.

### Roof Drainage into Taller Walls & Furniture-on-Cutout Checks (2026-11-30)

- [x] Added architectural checks preventing roofs from pitching into taller walls without a cricket and preventing floor-standing fixtures from overlapping floor cutouts, added 3-eave + 1-gable half-hip / flush tie-in roof support, and fixed attached 2-story garage roofs in QA plans:
  - `src/EstiSketch/Canvas/complex_roof.py` & `src/EstiSketch/Canvas/events_roof.py`: added `edge_offsets` support to `calculate_complex_roof_geometry()`, implemented 4-wall 3-eave + 1-gable half-hip topology (including shallow wings), and detected abutting taller walls so non-eave roof ties terminate flush (`offset = 0.0`) rather than protruding into upper stories.
  - `src/EstiSketch/geometry/design_checks.py`: added `fixture_floor_cutout_violations()` (triangulating concave room holes and floor openings plus `stair_footprint_parts` on `end_level_id`, while honoring `ceiling_only=True`) and `roof_pitch_into_wall_violations()` (flagging roof eave edges pitching into taller upper-story walls unless `has_cricket` is set), wired into `validate_project_layout_detailed()`.
  - `qa_test_plans/plans_complex.py`: reoriented the Level 1 attached garage gable roofs on Plans 14 (`14_two_story_attached_garage_hip.esk`) and 20 (`20_executive_two_story_custom_estate.esk`) perpendicular to the 2-story wall (North/South eaves, East/shared West gables), updated Plan 14 manual steps & QA checklist, and regenerated all 20 QA `.esk` archives and guides.
  - Added unit tests in `tests/test_design_checks.py`.

### Roof/Gable Level Isolation, Bathroom Wall Enclosure & Colonial Stair/Door Checks (2026-11-30)

- [x] Fixed floating Level 2 gables in 3D level isolation, enforced full wall enclosure for bathrooms/powder rooms and stair-vs-door clearance across both stair levels, and redesigned QA Plan 13 + stairs on Plans 14, 17, and 20:
  - `src/EstiSketch/Canvas/events_roof.py`, `src/EstiSketch/scene_ir/parsed.py`, `src/EstiSketch/scene_ir/schema.py`, `src/EstiSketch/scene_ir/builder.py`, `rust/crates/estisketch_3d_core/src/scene_ir.rs`, `rust/crates/estisketch_3d_core/src/mesher.rs`: resolved roof `layer_id`/`level_id` from bound walls (picking highest wall elevation rather than `active_layer_id`) and carried `GableInfillIR.level_id` through to `MeshPart`, hiding Level 2 roofs and gable infills cleanly when isolating Level 1.
  - `src/EstiSketch/geometry/design_checks.py`: added `bathroom_enclosure_violations()` requiring bathrooms/powder rooms to be bounded by walls on all sides, and extended `stair_landing_and_access_violations()` to check operable doors for both swing and 24" ingress/egress clearance on BOTH `start_level_id` and `end_level_id`.
  - `qa_test_plans/plans_complex.py`: enclosed Level 1 Powder Room in Plan 13 (`13_simple_two_story_colonial.esk`), hugged the straight stair against the North exterior wall with generous door clearance on Levels 1 & 2, tucked stairs flush against walls with clean door clearances on Plans 14, 17, and 20, and regenerated all 20 QA `.esk` archives and guides.
  - Rebuilt staged native extension via `python3 packaging/build_native_3d.py` and added regression tests in `rust/crates/estisketch_3d_core/src/mesher.rs`, `tests/test_design_checks.py`, and `tests/test_qa_plans.py`.

### Cathedral Pitched Ceilings & Chalet Gable Pitch Fix (2026-11-30)

- [x] Added pitched/cathedral ceiling support end-to-end and fixed `12_cathedral_sloped_wall_chalet.esk` so sloped walls and vaulted ceiling match the 10/12 gable roof:
  - `Room` (`src/EstiSketch/components.py`), XML serialization (`src/EstiSketch/project_io.py`), `ParsedRoom` (`src/EstiSketch/scene_ir/parsed.py`), and `RoomPropertiesWidget` (`src/EstiSketch/Dialogs/properties_dock.py`): added backwards-compatible `ceiling_type` (`"flat"` | `"cathedral"`) persisted via `<CeilingType>`.
  - `src/EstiSketch/scene_ir/solvers.py`: added `solve_room_ceiling_facets_3d()` to intersect each room polygon with overlying level roof facets—emitting pitched roof-following ceiling facets when `ceiling_type == "cathedral"` and auto-clipping any legacy flat ceiling that protrudes through an overlying roof slope.
  - `src/EstiSketch/scene_ir/schema.py`, `src/EstiSketch/scene_ir/builder.py`, Rust `estisketch_3d_core` (`scene_ir.rs`, `mesher.rs`), and `src/EstiSketch/blender_bridge/estisketch_to_hb5.py`: wired `ceiling_facets_m` and built downward-extruded pitched ceiling geometry tucked just below the roof soffit.
  - `qa_test_plans/plans_complex.py`: updated Plan 12's sloped gable walls and divider peak from `168"` (`14' 0"`) to `246"` (`20' 6"`) to match `10/12` pitch over the `15' 0"` half-span, set `"Vaulted Great Room"` to `ceiling_type="cathedral"`, and regenerated all 20 QA `.esk` archives and guides.
  - Rebuilt staged native extension via `python3 packaging/build_native_3d.py` and added regression tests in `rust/crates/estisketch_3d_core/src/mesher.rs`, `tests/test_scene_ir.py`, and `tests/test_qa_plans.py`.

### Conical / Radial Roof Support for Curved Walls & QA Plan 11/18 Sunroom Roofs (2026-11-30)

- [x] Added end-to-end conical/radial roof support for curved circular-arc walls and added the missing roofs over the curved sunroom (`11_bay_window_curved_sunroom.esk`) and curved rotunda foyer (`18_split_wing_curved_gallery_villa.esk`):
  - `src/EstiSketch/Canvas/complex_roof.py`: added `generate_curved_wall_roof()` generating 15°-stepped arc eave chords, radial hip lines meeting at `arc_center`, and the closed conical `outline_points` polygon (`arc_pts + [apex]`), wired into `calculate_complex_roof_geometry()` for a standalone curved eave wall or a curved eave paired with one straight tie-in/gable wall.
  - `src/EstiSketch/Canvas/events_roof.py`: updated `validate_roof_configuration()` to allow valid curved-wall conical roofs while still rejecting unsupported curved-wall combinations clearly.
  - `src/EstiSketch/Canvas/roof_solver.py`: preserved segmented arc `eave` lines on curved walls in `solve_and_clean_roof()` rather than flattening them to straight start-to-end chords, enabling `recalculate_roof()` pitch/overhang updates.
  - `src/EstiSketch/scene_ir/solvers.py`: updated `solve_roof_3d()` eave edge matching to compute radial distance to curved wall arcs (`abs(dist(mid, center) - radius)`) for accurate per-edge pitch/plate lookup across 3D conical facets.
  - `qa_test_plans/plans_complex.py`: added the 5/12 conical sunroom roof to Plan 11 and the 5/12 conical tile rotunda roof to Plan 18, updated their manual drawing guides, and regenerated all 20 `.esk` archives and guides via `qa_test_plans/generate_qa_plans.py`.
  - Added regression tests in `tests/test_roof_solver.py` (`test_curved_wall_conical_roof_generation_and_3d`) and `tests/test_qa_plans.py`.

### Curved Wall 3D 180-Degree Arc Sweep Fix (2026-11-30)

- [x] Fixed curved semicircular wall inversion in 3D (`11_bay_window_curved_sunroom.esk` and `18_split_wing_curved_gallery_villa.esk`):
  - `src/EstiSketch/geometry/arc_wall.py`: updated `normalize_signed_angle()` so signed angular spans wrap to closed `[-pi, pi]` (`while delta < -math.pi:`), preserving exact `+pi` vs. `-pi` sweep direction consistently with all 2D Cairo renderers.
  - `src/EstiSketch/scene_ir/solvers.py`: replaced `(a1 - a0 + math.pi) % (2.0 * math.pi) - math.pi` in `tessellate_curved_wall_points()` (which wrapped `+pi` to `-pi` and flipped 180° curved walls inward in `SceneIR` and Blender export) with `normalize_signed_angle(a1 - a0)`.
  - Added regression tests in `tests/test_blender_bridge.py` (`test_tessellate_curved_wall_points_semicircle_direction`) and `tests/test_qa_plans.py` validating curved wall 3D `SceneIR` vertices/midpoints match 2D `arc_wall_point(wall, 0.5)`.

### U-Shaped Multi-Wing Roof Solver & Concave Roof Normal Fix (2026-11-30)

- [x] Fixed broken U-shaped roof geometry reported on `08_u_shaped_atrium_ranch.esk` (`Canvas/complex_roof.py`, `Canvas/roof_solver.py`, `geometry/roof_solver.py`, `qa_test_plans/plans_complex.py`): added `'u_shape'` classification and exact 3-plane intersection `generate_u_shaped_roof()` solver (handling equal, narrower/wider unequal wings, hip and gable wing ends, and arbitrary rotations), preserved exact auto-generated roof junctions in `intersect_and_clean_lines()`, fixed `build_plane_equations()` concave courtyard inward normals via point-in-polygon detection, fixed Plan 15's swapped T-roof eave/gable wall indices, and regenerated all 20 QA `.esk` archives with 1.00x 3D facet coverage verification in `tests/test_roof_solver.py` and `tests/test_qa_plans.py`.

### Window Obstruction Prevention Across Layout Checks & Sample Plans (2026-11-30)

- [x] Added `"Window Obstruction"` architectural layout check (`geometry/design_checks.py`): implemented `fixture_window_violations()` and `_collect_fixture_window_issues()` in `validate_project_layout_detailed()`, flagging wall-adjacent upper cabinets, corner upper cabinets, range hoods, microwaves, wall ovens, tall pantries, refrigerators, ranges/cooktops, showers, bookshelves, mechanical units, and TV consoles in front of windows as well as sill-conflicting cabinets/appliances, while allowing base-height sinks/dishwashers beneath kitchen windows with proper sill height (`>= 36"`); verified with `tests/test_design_checks.py`.
- [x] Audited and fixed window obstructions across all 20 QA house plans (`qa_test_plans/plans_simple.py`, `qa_test_plans/plans_complex.py`, regenerated 20 `.esk` archives & manual guides) and the 3 demo houses (`examples/demo_houses/generate_demo_houses.py`, regenerated `.xml` projects), including fixing the T-shaped exterior wall opening indices in Plan 15; verified with `tests/test_qa_plans.py` and `tests/test_demo_houses.py`.

### Versioning Guidelines & 20 Progressive QA House Plans (2026-11-30)

- [x] Added mandatory **Release & Installer Build Versioning** policy to `AGENTS.md` (Section 6), requiring version increments prior to every installer/package build across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, and `construct.yaml` enforced by `packaging/qa_packaging.py --preflight`.
- [x] Created 20 progressive QA house plans (`.esk` archives + detailed step-by-step manual drawing guides + `README.md`) in `qa_test_plans/` (`builder_helpers.py`, `plans_simple.py`, `plans_complex.py`, `generate_qa_plans.py`) covering simple cabins, bisecting walls, garages/slabs, L/U/T footprints, curved walls & windows, sloped walls, 2- and 3-story stairs (straight, L-shaped, U-shaped, 3-winder, stacked spiral), double-height floor openings, dual roofs, layers, and groups; verified all 20 plans load, render, pass zero-error `validate_project_layout_detailed`, and build 3D `SceneIR` via `tests/test_qa_plans.py`.

### Wall Ray-Target Snapping & Object-to-Object Fixture Snapping (2026-11-30)

- [x] Fixed wall drawing and single-endpoint editing losing 90°/angle snapping when approaching a target wall (`snapping_manager.py`, `Canvas/events_wall.py`, `Canvas/events_edit.py`): added `SnappingManager.snap_ray_to_walls()` so active orthogonal/angle/perpendicular rays intersect straight and curved target walls (centerline, on-ray midpoint, or face edge) while preserving the snapped ray direction, ignoring self-intersections inside the starting wall's thickness, and keeping exact endpoint snaps highest priority; verified with `tests/test_wall_length_snapping.py`.
- [x] Added object-to-object fixture & cabinet snapping during placement and moving (`fixtures_catalog.py`, `Canvas/events_fixture.py`, `Canvas/events_edit.py`, `Canvas/events_selection.py`, `Canvas/render_fixtures.py`, `View3D/editor.py`): implemented `snap_fixture_to_fixtures()` with Z-band filtering (separating base cabinets, upper cabinets, and countertop fixtures), wall-tangent side abutment when wall-snapped, freestanding side/back/front abutment with flush edge alignment, SAT overlap rejection, cyan seam highlight guide (`fixture_snap_guide`) in 2D canvas, single- and multi-fixture 2D drag snapping, and 3D `Editor3DController` fixture-move snapping; verified with `tests/test_fixtures_and_cabinetry.py`.

### Open-Core Plugin Architecture Plan Update (2026-11-29)

- [x] Updated [docs/unified\_master\_plan.md](docs/unified_master_plan.md) and `TODO.md` to adopt the two-repo Open-Core model (`EstiSketch` public MIT core + `estisketch-pro` private commercial plugin).

### Bug Fix — Wall Selection & Shift-Click Jumping Around Rooms (2026-11-29)

- [x] Fixed walls jumping onto nearby room corners on single click or Shift-click multi-selection (`Canvas/canvas_events.py`, `Canvas/events_selection.py`, `Canvas/events_edit.py`, `bug_report.py`): added a 4 px click-vs-drag threshold (`DRAG_THRESHOLD_PX`) before snapping/translating in single-wall, wall-handle, multi-object, room, and group drags; skipped drag/handle initiation when Shift-clicking an item (`SHIFT_MASK`); gated undo snapshots on actual drag movement; and unwrapped dict-formatted `selected_items` in bug-report diagnostics; verified with `tests/test_selection_click_no_jump.py`.

### Bug Fix — Door & Window Persistence / 3D Visibility Across Undo/Redo (2026-11-28)

- [x] Fixed doors & windows vanishing from 3D and saving with `<WallReference set_index="-1" wall_index="-1" />` (`Canvas/canvas_state.py`, `project_io.py`, `scene_ir/parsed.py`): switched `save_state()` and `restore_state()` to a single shared `copy.deepcopy(state)` memo pass so `(wall, opening, ratio)` tuples keep live `Wall` object identity across Undo/Redo, added `_rebind_opening_walls()` recovery on state restore, and added `wall.identifier` (`wall_id`) fallback mapping in `project_io.py` and `scene_ir/parsed.py`; verified with `tests/test_opening_wall_identity_undo.py`.

### Stage 1 — In-App Bug Reporter & End-to-End Packaging QA (2026-11-28)

- [x] Added In-App Bug Reporter (`bug_report.py`, `bug_report_capture.py`, `Dialogs/bug_report_dialog.py`, `file_menu.py`, `Dialogs/help_dialog.py`, `main.py`): automatically captures current view (`2d` Cairo viewport, `3d` EGL snapshot, or `split` side-by-side composite), gathers system/canvas/levels/layers/object counts/selection/sanitized settings diagnostics, lets users preview & recapture screenshot, copy GitHub-ready Markdown, open GitHub Issues, or export an atomic `.zip` bug bundle (with optional `project.esk`); verified with `tests/test_bug_report.py`.
- [x] Added End-to-End `v1.0 Free` Packaging Fixes & QA Script (`packaging/qa_packaging.py`, `pyproject.toml`, `packaging/estisketch.spec`, `packaging/build_windows_installer.ps1`, `conda-recipe/bld.bat`, `conda-recipe/meta.yaml`, `sample_projects.py`, `.github/workflows/release.yml`): bundled `assets_3d/` and `examples/` across PyInstaller, setuptools, Conda/Constructor, and `.deb`, added `<sys.prefix>/share/estisketch/examples` discovery, fixed Windows `rust/` staging and hardcoded workflow version checks, and built `packaging/qa_packaging.py` for preflight, `.deb` extraction smoke testing, AppImage verification, and Windows installer validation; verified with `tests/test_packaging_qa.py` and `python3 packaging/qa_packaging.py --preflight --deb --cleanup`.

### Stage 1 — Sweet Home 3D (`.sh3d`) Export & Importer Upgrade (2026-11-28)

- [x] Implemented headless Sweet Home 3D (`.sh3d`) export (`sh3d_exporter.py`, `file_menu.py`, `main.py`): writes `Home.xml` (cm/radians) with embedded `.obj` placeholder models and blueprint images covering levels, straight/sloped/curved walls (colors, finishes, baseboards), rooms, doors/windows, fixtures/cabinets/furniture, stairs, dimensions/chains, text labels, polylines, and compass under `File > Export Sweet Home 3D (.sh3d)...`.
- [x] Upgraded and verified `.sh3d` importer (`sh3d_importer.py`, `main.py`): expanded `import_sh3d` + `apply_sh3d_import_to_canvas` to restore levels, layers, compass, per-layer wall chains (fixing directional swaps on wall reversal), rooms, all door/window subtypes (per-level wall matching), 46-symbol keyword-inferred fixtures, stairs with automatic floor cutouts, dimensions, texts, polylines, and background blueprint images, plus error dialogs on failure; verified with `tests/test_sh3d_roundtrip.py` and `tests/test_bugs_sh3d_and_room.py`.

### Stage 1 — Room Tags, Basic Summary Panel & PNG/JPG Image Export (2026-11-28)

- [x] Added On-canvas & Print Room Tags + Free-tier Basic Summary Panel (`geometry/room_summary.py`, `components.py`, `project_io.py`, `config.py`, `settings_schema.py`, `Canvas/wall_room_renderer.py`, `Canvas/canvas_draw.py`, `Dialogs/properties_dock.py`, `Dialogs/summary_panel.py`, `file_menu.py`, `main.py`): added persistent `room_number`, `show_tag`, `show_area`, `show_perimeter`, global `SHOW_ROOM_TAGS` toggle, hole-avoiding & concave-safe `polygon_label_anchor`, rounded room tag pills on 2D canvas & prints, `RoomPropertiesWidget` tag/metric controls, live `BasicSummaryPanel` inside the dock idle view + pop-out `File > Project Summary...` window (with per-level filtering and clipboard copy); verified with `tests/test_room_tags_and_summary.py` and `tests/test_properties_dock_tabs.py`.
- [x] Added 2D & 3D PNG / JPG Image Export (`image_export.py`, `Dialogs/image_export_dialog.py`, `View3D/viewport.py`, `file_menu.py`, `main.py`): added Cairo 2D floor plan export (with transparent PNG option and North compass), 3D EGL offscreen RGBA/PNG/JPEG snapshot export (`render_snapshot_rgba` + `Snapshot` HUD button), and `File > Export Image (PNG / JPG)...` dialog with presets, custom resolution, level selector, and JPEG quality; verified with `tests/test_image_export.py`.

### Stage 1 — Help Center & Built-in Sample Projects (2026-11-28)

- [x] Replaced placeholder Help dialog with searchable Help Center (`help_content.py`, `Dialogs/help_dialog.py`, `main.py`): added 8 structured documentation guides, live contextual active-tool banner & filterable Tool Reference reusing `Resources/tool_hints.py`, complete 2D/3D keyboard shortcuts cheat sheet, 3 step-by-step Starter Tutorials with direct sample-project launch buttons, and multi-token search across all entries; verified with `tests/test_help_and_samples.py`.
- [x] Surfaced built-in Sample Projects in-app (`sample_projects.py`, `file_menu.py`, `main.py`, `packaging/estisketch.spec`, `packaging/build_deb.py`): added `File > Sample Projects` submenu categorized into `Demo Houses` and `Bathroom Remodel Options` (10 bundled projects), safe unsaved-copy loading (`current_filepath = None` with dirty-state prompt), and packaging rules for `.deb` and PyInstaller bundles; verified with `tests/test_help_and_samples.py`.

### Stage 1 — Settings Reorganization, Auto-Save & Crash Recovery (2026-11-28)

- [x] Reworked Settings UI (`settings_schema.py`, `Dialogs/settings_ui.py`, `config.py`, `Canvas/canvas_state.py`, `Canvas/canvas_draw.py`, `snapping_manager.py`, `main.py`): replaced the flat 43-row dialog with a 5-category `Gtk.StackSidebar` + `Gtk.Stack` interface (`General & Canvas`, `Files & Recovery`, `Snapping & Precision`, `Drawing Defaults`, `3D & Integrations`), added `Restore Defaults` and `depends_on` sensitivity wiring, removed unwired/dead controls (`UNITS`, `DEFAULT_ROOM_HEIGHT`, `WALL_DISPLAY_PATTERN`, `CONSTRUCTION_TYPE`, etc.), and wired `ENABLE_UNDO_REDO_LIMIT`, `SNAP_TO_ANGLE_INCREMENT`, `SHOW_MEASUREMENT_HINTS`, `DEFAULT_FILE_FORMAT` (`.esk`/`.xml`), and `MAX_RECENT_FILES`; verified with `tests/test_settings_and_schema.py`.
- [x] Implemented periodic auto-save, rolling project backups, and startup crash recovery (`autosave.py`, `Dialogs/recovery_dialog.py`, `config.py`, `main.py`): added per-session `.esk` + `.json` recovery snapshots under the per-user config directory (`autosave/`), live-PID and archive validation filtering, startup `Recover Unsaved Work` prompt (`Recover Selected`, `Decide Later`, `Discard All`), collision-free rolling backups before overwriting existing `.esk`/`.xml` files (`backups/` with configurable `MAX_BACKUP_COUNT`), and clean session teardown; verified with `tests/test_autosave_and_recovery.py`.

### Backlog Audit & Roadmap Triage (2026-11-27)

- [x] Created [docs/unified\_master\_plan.md](docs/unified_master_plan.md) unifying the Monetization Roadmap, 3D Asset Library Plan, Native 3D/Blender/SH3D specs, and backlog audit, and aligned `TODO.md` to Stages 1–6.
- [x] Checked off previously completed core backlog items verified against the codebase: automatic room area calculations (`geometry/room_holes.py`), basic 3D modeling/view (`View3D/`, `rust/crates/estisketch_3d_core`), 3D orbit & walkthrough navigation (`estisketch_3d_gl/src/camera.rs`), 3D material textures (`estisketch_3d_gl/src/shaders.rs`), and living/bedroom/dining/office furniture library (`fixtures_catalog.py`, `estisketch_3d_core/src/fixtures.rs`).

### High Priority Feature Completion (2026-11-27)

- [x] Added Primary Suite Direct Access architectural layout check (`geometry/design_checks.py`): enforced that any primary/master/en-suite bathroom must have a direct door, pocket door, or >=30" open passage to a primary/master bedroom on the same level (`primary_bath_access_violations`, `"Primary Suite Access"` category in `LayoutChecksDialog`); verified with `tests/test_design_checks.py`.
- [x] Completed remaining architectural layout checks & GUI (`geometry/design_checks.py`, `Dialogs/layout_checks_dialog.py`, `file_menu.py`, `main.py`, `examples/demo_houses/generate_demo_houses.py`): added `opening_ingress_egress_violations`, `kitchen_sink_window_violations`, `door_swing_direction_violations`, `kitchen_island_and_walkway_violations`, `room_access_violations`, and `validate_project_layout_detailed` (`LayoutIssue`); added non-modal `"Check Architectural Layout..."` window (`Ctrl+Shift+L`) with category filtering and click-to-focus; resolved all newly caught issues in the 3 demo houses; verified with `tests/test_design_checks.py` and `tests/test_demo_houses.py`.
- [x] Standalone Blender integration using EstiSketch's own 3D assets (`docs/blender_standalone_plan.md`, `blender_bridge/estisketch_to_blender.py`, `blender_bridge/launcher.py`, `config.py`, `Dialogs/settings_ui.py`, `main.py`): exports `project.glb` + `scene_manifest.json` from `native_3d` / `assets_3d` (no Home Builder 5 add-on required), imports and groups meshes cleanly in Blender with full `Ctrl+S` live delta sync back into EstiSketch, and adds `BLENDER_ASSET_SOURCE` (`estisketch` / `auto` / `hb5`) in Settings so Home Builder 5 remains an optional feature when installed; verified with `tests/test_blender_standalone.py` (including live `blender --factory-startup`).

### 3D Rendering & Geometry Bug Fixes (2026-11-27)

- [x] Procedural sinks now look like real sink bowls (`estisketch_3d_core/src/sinks.rs`, `cabinets.rs`, `fixtures.rs`, `mesher.rs`): vanity/sink-base/drop-in kitchen sinks have a sloped-wall bowl with flat floor, raised rim flange, chrome drain and faucet; the countertop slab and cabinet carcass are cut open at each bowl (single/double bowls), and pedestal/utility sinks carve a recessed basin cavity instead of a flat raised panel (`sink_base_cabinet_has_countertop_cutout_and_deep_bowl`, `kitchen_sink_fixture_hangs_below_counter_instead_of_raised_block`).

### 3D Rendering & Geometry Bug Fixes (2026-11-26)

- [x] Replaced manual "Push to Blender" / "Pull from Blender" menu items with a seamless one-click `"Open 3D in Blender..."` live sync workflow (`blender_bridge/launcher.py`, `blender_bridge/blender_live_sync.py`, `blender_bridge/live_delta.py`, `blender_bridge/estisketch_to_hb5.py`, `file_menu.py`, `main.py`): launches Blender with custom `.glb` assets loaded, adds solid placeholder geometry for any fixture missing solid faces, saves `model.blend` into the session folder, and automatically syncs object moves, mesh edits, and new modeled objects back into EstiSketch (as one atomic undo step) every time the user saves (`Ctrl+S`) in Blender (`tests/test_blender_live_sync.py`).
- [x] Fixed 3D stair floor/ceiling cutouts (`scene_ir/solvers.py::compute_stair_footprint_parts`, `estisketch_3d_core/src/mesh.rs::push_extruded_polygon`): unified `l-shaped`, `u-shaped`, `straight`, and `spiral` stair cutouts into single simple non-overlapping polygons (avoiding `earcutr` seam/overlap artifacts across stair wells and landings) and added supporting-edge room boundary clipping so wall-flush stair openings triangulate cleanly (`test_stair_floor_cutouts_are_single_clean_polygons_and_match_house2_net_area`, `stair_cutout_flush_against_room_wall_is_clipped_not_dropped`).
- [x] Fixed corner base cabinet countertops and backsplashes (`estisketch_3d_core/src/cabinets.rs`): added dedicated L-notched countertop extrusion (`emit_corner_countertop`) so corner countertops match the inside corner notch instead of jutting into the kitchen space, added dual-wall backsplashes along both `-X` and `+Y` host walls, and aligned 3D L-carcass/door arms with 2D 24"/12" geometry (`corner_base_cabinet_countertop_is_notched_with_dual_backsplash`).
- [x] Fixed concrete floor rendering with roof shingle shader lines (`mesh.rs`, `materials.rs`, `estisketch_3d_gl/src/shaders.rs`): added distinct `MaterialStyle::Concrete = 8` for `concrete_stipple` garage floors, concrete wall finishes, and foundation footers with troweled aggregate stipple + expansion joint grooves separated from `MaterialStyle::Shingle` and `MaterialStyle::Stone` (`concrete_floor_uses_concrete_material_style_not_shingle_or_stone`).
- [x] Fixed U-shaped and L-shaped stair upper flight alignment (`estisketch_3d_core/src/mesher.rs`): aligned Flight 1 step count/run, stair well gap (`inner_radius_m`), landing bounds, and Flight 2 left/right turn origin & orientation with `compute_stair_railing_paths_3d` so upper steps sit inside the upper railings (`u_shaped_stair_upper_flight_aligns_with_railing_bounds`).

### Native 3D Engine — Phases 5 & 6 (2026-11-26)

- [x] Implemented portable `.esk` ZIP project bundle (`esk_archive.py`, `project_io.py`, `Canvas/`, `View3D/viewport.py`, `main.py`) packing `manifest.json`, `project.xml`, `views.json`, `overrides_3d.json`, file-backed `blueprints/`, embedded `assets/*.glb`, `sync/blender_state.json`, and optional `preview.png` with automatic ZIP-magic & extension detection and full backwards-compatible `.xml` save/load (`tests/test_esk_archive.py`) (2026-11-26).
- [x] Added `.glb`, `.gltf`, and `.obj` 3D model import (`estisketch_3d_core/src/{assets,glb_export}.rs`, `estisketch_3d_py`, `native_3d.py`, `CustomAsset`, `File > Import 3D Asset`) with pure-Rust Andrew monotone chain 2D convex-hull footprint projection, FNV-1a mesh hashing, 2D plan silhouette rendering (`Canvas/canvas_draw.py`), and `SceneIR` 3D instantiation (`scene_ir/{parsed,builder}.py`, `mesher.rs`) (2026-11-26).
- [x] Implemented the Two-Tier Blender Sync protocol (`blender_bridge/blender_sync.py`, `blender_bridge/estisketch_sync_addon.py`, `Dialogs/blender_import_dialog.py`): glTF scene export with embedded `estisketch_id` extras, MIT Blender N-panel add-on (`ESTISKETCH_OT_export_delta`), `.esk-delta.zip` classification into Tier 1 parametric updates / Tier 2A `override_3d` / Tier 2B `custom_asset` with boilerplate filtering, atomic single-Undo application, locked-object enforcement, and parametric override reset (`tests/test_blender_sync.py`) (2026-11-26).
- [x] Updated Debian `.deb` (`packaging/build_deb.py`), PyInstaller AppImage (`packaging/estisketch.spec`, `packaging/build_pyinstaller_appimage.sh`), Conda/Pixi/Windows (`pyproject.toml`, `conda-recipe/`, `pixi.toml`), and GitHub Actions release pipelines (`.github/workflows/release.yml`) to compile and bundle `_native_3d` and recompiled `src/EstiSketch/_native_3d.abi3.so` (2026-11-26).

### Native 3D Engine — Phase 4 (2026-11-26)

- [x] Implemented MRT Screen-Space Ambient Occlusion (SSAO) with 16-tap depth/normal sampling, depth-aware bilateral blur, and screen-space crease outline composite pass (`estisketch_3d_gl/src/{shaders,lib}.rs`), headless Linux EGL offscreen renderer (`estisketch_3d_gl/src/offscreen.rs`), PyO3 offscreen RGBA8 capture & `Viewport3DWidget` SSAO toggle/PNG snapshot helper (`native_3d.py`, `View3D/viewport.py`), and automated visual regression tests rendering all 3 demo houses (`tests/test_view_3d_render.py`) (2026-11-26).

### Native 3D Engine — Phase 3 (2026-11-26)

- [x] Implemented pure-Rust triangle BVH raycast picking (`picking.rs::ScenePicker`, honoring `Auto-Hide Roofs` and Dollhouse level visibility), OpenGL selection/hover shader highlighting & 60 FPS GPU `TransformPreview` transforms (`estisketch_3d_gl`), PyO3 bindings, headless `Editor3DController` (`View3D/editor.py`), bidirectional 2D↔3D selection synchronization, constrained door/window chain sliding with live clearance HUD, floor-constrained & wall-clamped fixture drag/rotation (`R`/`Shift+R`/`Alt+Drag`), 3D Paint / Material Brush + room-wide `Shift+Click` + `Alt+Click` eyedropper, and direct wall-height & roof-pitch dragging with single-snapshot undo/dirty safety; verified with `tests/test_view_3d_editing.py` and recompiled `_native_3d.abi3.so` (2026-11-26).

### Native 3D Engine — Phase 2 (2026-11-26)

- [x] Fixed 3D wall outer-corner miter sign & baseboard corner extensions (mitering exterior corners to exact closing points instead of 45° chamfers) and upward roof-deck extrusion above eave top plates in `estisketch_3d_core/src/mesher.rs`; added regression tests and recompiled `_native_3d.abi3.so` (2026-11-26).
- [x] Implemented clean-room multi-part parametric doors, windows & garage doors (`openings.rs`: casing/jambs/sill nose, paneled/glazed leaves, patio sliders, bi-folds, hardware handles) and mitered 2-tier beveled baseboards (`mesher.rs`) (2026-11-26).
- [x] Implemented wall-aware shaker cabinets & vanities with automatic collinear/L-corner cabinet-run detection (`cabinets.rs`), merging adjacent countertops and backsplashes seamlessly and suppressing interior end panels (`tests/test_scene_ir.py`) (2026-11-26).
- [x] Implemented detailed multi-part procedural builders for all remaining non-cabinet plumbing, appliance, laundry, HVAC, and furniture symbols (`fixtures.rs` covering all 46 `fixtures_catalog.py` symbols with zero box placeholders), plus pure-Rust `.glb` asset loading (`assets.rs`) and `CC0-1.0` asset pack (`assets_3d/manifest.json`, `LICENSES.md`) (2026-11-26).

### Native 3D Engine — Phase 1 (2026-11-26)

- [x] Implemented structural 3D procedural mesher (`estisketch_3d_core`: `mesh.rs`, `materials.rs`, `mesher.rs`) supporting mitered/sloped walls with 2D opening cutouts & reveals, baseboards, doors/windows with glass, `earcutr`-holed room slabs & ceilings, pitched roof decks & gable infills, footers, rim bands, stairs & railings, and cabinets/fixtures; added binary glTF 2.0 `.glb` export (`glb_export.rs`, `File > Export 3D Model (.glb)...`) (2026-11-26).
- [x] Implemented OpenGL 3.3 Core stylized renderer (`estisketch_3d_gl`: `camera.rs`, `loader.rs`, `shaders.rs`, `lib.rs`) with 2048x2048 PCF sun shadows, procedural GLSL material shaders (`Wood`, `Tile`, `Brick`, `Siding`, `Stone`, `Shingle`, `Glass`), `Textured` / `Clay` / `Sketch` / `X-Ray` visual styles, Orbit & Walkthrough cameras, and Dollhouse level slicing + Auto-Hide Roofs (2026-11-26).
- [x] Embedded live GTK4 `Gtk.GLArea` viewport (`View3D/viewport.py`, `main.py` `[ 2D | Split | 3D ]` header switcher & lazy delta sync), extended PyO3 bindings (`estisketch_3d_py`, `native_3d.py`), compiled `_native_3d.abi3.so`, and added mesh/GLB/viewport tests in `tests/test_scene_ir.py` & `tests/test_view_3d.py` (2026-11-26).

### Native 3D Engine — Phase 0 (2026-11-26)

- [x] Extracted shared pure-Python Layer 1 parsing and geometry solvers from `blender_bridge/estisketch_to_hb5.py` into `scene_ir/` (`parsed.py`, `solvers.py`, `schema.py`, `builder.py`), added `parse_estisketch_canvas`, canonical `SceneIR` v1 / `SceneDeltaIR` serialization, and `diff_scene_ir`, and kept `estisketch_to_hb5.py` Layer 2 + standalone CLI parity intact via re-exports (`tests/test_blender_bridge.py`, `tests/test_scene_ir.py`) (2026-11-26).
- [x] Scaffolded Rust 3D workspace under `rust/` (`crates/estisketch_3d_core`, `crates/estisketch_3d_gl`, `crates/estisketch_3d_py` PyO3 `abi3-py310` module `_native_3d`), added `packaging/build_native_3d.py`, optional Python wrapper `native_3d.py`, `.gitignore` rules, and `.github/workflows/release.yml` Rust test/build CI steps; verified with `cargo test`, `pyrefly`, `pytest`, and `flake8` (2026-11-26).

### Code Quality & Tooling (2026-11-26)

- [x] Added Section 7 (`Rust Coding Guidelines`) and mandatory native extension rebuild/staging verification rules (`cargo fmt`, `cargo clippy`, `cargo test`, and `packaging/build_native_3d.py` for immediate testing after Rust changes) to `AGENTS.md` (2026-11-26).
- [x] Cleared all Pyrefly diagnostics across `src/EstiSketch/` (196 errors and 58 warnings down to 0/0): added `ArcOpeningCutout` `TypedDict` in `geometry/arc_wall.py`, aligned `CanvasArea` and mixin attribute annotations (`CanvasDrawMixin`, `CanvasEventsMixin`, `CanvasSelectionMixin`, `CanvasToolMixin`, `CanvasToolsMixin`, `CanvasWallMixin`), fixed `NameError` shortcut calls (`_open_fixture_browser` / `_open_kitchen_layout_dialog`) and `on_status_update` annotation in `main.py`, added null/bounds narrowing across `Canvas/`, `geometry/roof_solver.py`, and `blender_bridge/estisketch_to_hb5.py`, typed `fixtures_catalog.py` builders as `List[Fixture]`, and removed redundant `int`/`bool`/`str` conversions (2026-11-26).
- [x] Updated `AGENTS.md` to require logging all completed fixes/features in `TODO.md` under `## Done ✅` and to forbid `Any` type hints unless no other single correct type hint exists (2026-11-26).

### Bug fixes (2026-11-26)

- [x] Expanded architectural layout checks (`geometry/design_checks.py`) and demo houses (`examples/demo_houses/generate_demo_houses.py` + regenerated XMLs): added pocket door cavity clearance (`pocket_door_violations`), bathroom door ingress/egress and toilet front clearance (`bathroom_clearance_violations`), sink/vanity front clearance (`sink_and_vanity_clearance_violations`), bathtub drain-end plumbing-wall check (`bathtub_drain_wall_violations`), laundry appliance front door-opening clearance (`laundry_appliance_violations`), and corrected bi-fold orientation in `door_swing_polygon`; tests in `tests/test_design_checks.py` and `tests/test_demo_houses.py` (2026-11-26).
- [x] Pocket doors now reserve a total rough frame width of `2 * callout + 2"` (e.g., `6' 2"` for a `3' 0"` door): added `pocket_door_total_width` & `pocket_door_extents` and extended `resolve_opening_on_chain` (`geometry/wall_chain.py`), wired clamping into door placement/ghost/dragging (`Canvas/events_tools.py`, `Canvas/canvas_events.py`, `Canvas/events_edit.py`), drew the dashed pocket cavity frame (`Canvas/door_window_renderer.py`), and added a Pocket Frame Width readout in `DoorPropertiesWidget` (`Dialogs/properties_dock.py`); tests in `tests/test_wall_chain_openings.py` and `tests/test_wall_finishes.py` (2026-11-26).
- [x] Multi-object dragging (`Canvas/multi_move.py`, `Canvas/events_selection.py`, `Canvas/events_edit.py`, `Canvas/canvas_events.py`) now translates heterogeneous and multi-item selections together without collapsing selection on press, double-moving hosted openings/room vertices, or losing connected adjoining wall joints; tests in `tests/test_multi_object_move.py` (2026-11-26).
- [x] Asymmetric roof pitch settings now move the ridge cleanly across rectangular gables (including reordered or split eaves), rectangular/square hip roofs (weighted straight-skeleton wavefront), L-shaped, and T-shaped roofs even when custom/edited roof lines exist (`Canvas/complex_roof.py`, `Canvas/events_roof.py`, `Canvas/roof_solver.py`, `Dialogs/properties_dock.py`, `Canvas/canvas_draw.py`); tests in `tests/test_roof_solver.py` (2026-11-26).
- [x] Double-clicking inside any closed wall loop now reliably creates a room to the interior wall faces across single/multi wall sets, split walls, and interior partition T-junctions without duplicating manually finalized rooms (`geometry/room_loop.py`, `Canvas/canvas_geometry.py`, `Canvas/events_room.py`); tests in `tests/test_room_inner_polygon.py` (2026-11-26).
- [x] Added architectural layout checks (`geometry/design_checks.py`) verifying furniture/fixture wall clearance, door-swing clearance, stair top/bottom landings, second-story flushness, and unobstructed stair access; wired live wall clamping into 2D fixture placement/dragging/rotation (`Canvas/events_fixture.py`, `Canvas/events_edit.py`), aligned U-shaped stairs in Blender export (`blender_bridge/estisketch_to_hb5.py`), and fixed all violations in the 3 demo houses (`examples/demo_houses/generate_demo_houses.py` + regenerated XMLs); tests in `tests/test_design_checks.py` and `tests/test_demo_houses.py` (2026-11-26).
- [x] Mitered 3D footers at wall corners (`compute_mitered_strip_polygons`, `_build_level_footers` in `blender_bridge/estisketch_to_hb5.py`); tests in `tests/test_blender_bridge.py` (2026-11-26).
- [x] Exterior rim-band walls cover upper-level floor perimeter grooves (`_build_level_rim_bands` in `blender_bridge/estisketch_to_hb5.py`) matching the exterior wall finish; verified on House 2 in Blender (2026-11-26).
- [x] Interior L-/Z-wall chains now orient head-to-tail and compute per-level miters (`orient_interior_wall_chains`, `compute_level_wall_miters` in `blender_bridge/estisketch_to_hb5.py`) without flipping T-junctions or cross-level seams; tests in `tests/test_blender_bridge.py` and verified in Blender (2026-11-26).
- [x] Blender export now supports doors and windows that straddle collinear split walls (`collinear_parsed_wall_chain`, `resolve_opening_chain_placement`, and `_apply_neighbor_opening_cuts` in `blender_bridge/estisketch_to_hb5.py`): openings keep their un-clamped position across the wall chain, preserve interpolated heights, cut neighboring overlapped walls (including reversed-direction segments), and exclude baseboards across all overlapped segments; tests in `tests/test_blender_bridge.py` (2026-11-26).
- [x] Doors/windows can now be placed (and dragged) anywhere along a run of collinear split walls, straddling the junction, without merging walls (so per-wall asymmetric heights are kept): the host is the wall containing the opening's centre and the jambs may extend onto the neighbour (`geometry/wall_chain.py`, used by `_locate_on_wall` and door/window dragging). Split Wall now re-homes doors/windows onto the correct half, and an optional right-click **Merge Walls** exists (`geometry/wall_merge.py`). Tests in `tests/test_wall_chain_openings.py`, `tests/test_wall_merge.py` (2026-11-26).
- [x] Roofs over split walls: collinear consecutive walls are merged into one side before shape classification/solving (`merge_collinear_items` in `Canvas/complex_roof.py`), so ridge/hip lines match the unsplit building; tests in `tests/test_roof_split_walls.py` (2026-11-26).
- [x] File > New now fully resets the canvas (all object lists, levels/layers, selection, undo history, project settings) via headless `Canvas/project_reset.py`; tests in `tests/test_project_reset.py` (2026-11-26).
- [x] Objects under a roof (rooms, and by extension stairs/fixtures) can be selected and moved again: the roof surface is now hit-tested last; tests in `tests/test_selection_under_roof.py` (2026-11-26).

### v0.4.0-beta (2026-11-23)

- [x] Release prep for `0.4.0-beta`: bumped version from `0.3.0-alpha` to `0.4.0-beta`, consolidated Python packaging metadata in `pyproject.toml` (removed `setup.cfg`), fixed `EstimatorApp._save_settings` & `config.py` to write to per-user writable config (`~/.config/estisketch` / `%APPDATA%\EstiSketch`) and merge defaults on load, updated `.deb` (`packaging/build_deb.py`), AppImage (`packaging/estisketch.spec`, `packaging/build_pyinstaller_appimage.sh`), and Windows Conda `constructor` `.exe` (`conda-recipe/`, `construct.yaml`, `menu/`, `packaging/make_ico.py`, `packaging/build_windows_installer.ps1`, `pixi.toml`) pipelines, added `.github/workflows/release.yml`, and updated `RELEASE_NOTES.md` & `README.md` (2026-11-23).
- [x] Ignore and untrack Windows & Linux package build artifacts (`build_deb/`, `build_pyinstaller/`, `dist/`, `pixi.zip`, `build/`, `.build_venv/`, `.flatpak-builder/`, `.venv/`, `.pytest_cache/`, and package/installer binary extensions) from `origin/Dev` while keeping packaging recipes/scripts tracked (2026-11-23).
- [x] Architectural Fixtures, Cabinetry, Countertops & Appliances (SH3D parity Phase 5): Added 30-symbol procedural `Fixture` catalog (`fixtures_catalog.py`, `components.py`) covering kitchen base/upper/tall/corner cabinets, bath vanities & plumbing fixtures (toilets, sinks, bathtubs, showers, W/D), major appliances, and HVAC/utility units; 3-pass AIA Cairo renderer (`render_fixtures.py`) with opaque base floor-pattern masking, overhung countertops, drop-in sinks/cooktops, and dashed uppers; surface mounting & elevation (`floor` vs `slab` `slab_thickness` auto-resolve); straight & arc wall snapping and 15°-snapped handle rotation; searchable `FixtureBrowserDialog`, 9-preset `KitchenLayoutDialog` (`one_wall`, `galley`, `l_shaped`, `u_shaped`, `g_shaped`, `peninsula`, `island`, `vanity_single`, `vanity_double`), and 2-click `draw_cabinet_run` tool producing individually-editable `Fixture` items; Properties dock tab, Layers panel filtering/badges, and `<Fixtures>` XML save/load (2026-11-23).
- [x] Arc wall snapping & tangent cuts (SH3D parity Phase 1): added pure-Python `arc_wall.py` geometry helpers; `SnappingManager` support for curved-wall true arc midpoints, concentric face edges, line-arc & arc-arc intersections, tangent-from-point & tangent-continuation snapping (with cyan guide in `draw_snap_indicator`), and radial perpendicular snapping; fixed CW & 0/2π seam placement & dragging in `_locate_on_wall` / `dragging_door_window`; added annular-sector + radial-jamb tangent cutouts in `_draw_opening_cutout` and curved per-side wall finish/baseboard arcs in `_draw_wall_side_accents`; tests in `tests/test_arc_wall_snapping_and_cuts.py` (2026-11-23).
- [x] Manual Floor Opening tool (Phase 4 Room Cutouts follow-up): added first-class `FloorOpening` component (`opening`, `atrium`, `lightwell`, `courtyard`, `elevator`, `shaft`, `double_height`), ear-clip triangulation & concave/convex clipping in `geometry/room_holes.py` (`compute_opening_holes`, `triangulate_polygon`, `sync_stair_holes`), toolbar button (`O`) + hints + rubber-band polygon tool (`Canvas/events_room.py`), selection/vertex/drag/group/undo-redo integration, architectural X-cross + label rendering (`draw_floor_openings`), `FloorOpeningPropertiesWidget` (including `ceiling_only` toggle), `LayersPanel` Objects explorer integration, `<FloorOpenings>` XML persistence, and tests in `tests/test_floor_openings.py` (2026-11-23).
- [x] Per-side wall finishes & baseboards (SH3D parity Phase 4): added `left_finish`/`right_finish`, `left_color`/`right_color`, and `left_baseboard`/`right_baseboard` on `Wall`, 2D side color & baseboard trim indicators in `draw_walls`, `WallPropertiesWidget` controls + Swap Left/Right, XML persistence, and tests in `tests/test_wall_finishes.py` (2026-11-23).
- [x] Floor texture patterns (SH3D parity Phase 4): pure-Cairo procedural fills (`Canvas/floor_patterns.py`) for wood plank, LVP/laminate plank, herringbone, chevron wood, tile grids (12"/18"/24"), 1/2 & 1/3 offset tile, hexagon & basketweave tile, plush & Berber weave carpet, and concrete stipple with per-room pattern rotation & scale, hole-clipped rendering in `draw_rooms`, `RoomPropertiesWidget` controls, XML persistence, and tests in `tests/test_floor_patterns.py` (ceiling patterns deferred to 3D) (2026-11-23).
- [x] Level onion-skinning ghosting (SH3D parity Phase 6): `ghost_level_id` (`Off` / `Below (N-1)` / `Above (N+1)` / explicit level) & `ghost_opacity` (default 0.25) on `CanvasArea`, muted background render pass (`draw_ghost_level`, excluded from print/PDF/SVG), Ghost dropdown + opacity slider in `LayersPanel`, and XML persistence; tests in `tests/test_level_ghosting.py` (2026-11-23).
- [x] Compass rose / north azimuth (SH3D parity Phase 6): `canvas.north_angle`, interactive draggable top-right compass overlay in `Canvas/compass.py` & `canvas_draw.py` (double-click resets to 0°), undo/redo & XML persistence, and North cell in the print/SVG title block; tests in `tests/test_compass_rose.py` (2026-11-23).
- [x] Room hole UI controls: "Opening clearance (in)" spinner in the stair properties panel and a project-level "Cut lower-level ceiling under stairs" switch in Settings (saved in the project file) (2026-11-23).
- [x] Room tool snapping & hover guides (SH3D parity Phase 1): rooms now snap to wall edges/faces/centerlines/endpoints like walls (shared `_compute_room_snap`; previously the snap result was discarded), snap indicators show while hovering in wall and room modes before the first click, and double-click inside a closed wall loop creates a room on the inside wall faces (`_get_wall_set_inner_polygon`). Tests in `tests/test_room_inner_polygon.py` (2026-11-23).
- [x] Object grouping & unit manipulation (`ObjectGroup`, `CanvasGroupMixin`, `Ctrl+G` / `Ctrl+Shift+G`, canvas dashed bounding box + interactive rotation handle, unit move/rotate/lock/hide/delete/move-layer-or-level, right-click context menu, undo/redo, and XML project persistence) (2026-11-18).
- [x] All Objects explorer & enhanced object management in the Layers & Objects sidebar (unified searchable/filterable list of all objects & groups across all layers/levels, per-object selection sync, hide, lock, delete, custom names, multi-line comments with `💬` indicator, move between layers/levels, and XML persistence for `custom_name`, `comment`, `visible`, `locked`) (2026-11-18).
- [x] It is really hard to draw precise length walls. We need to make walls draw in increments of 0.25" or something like that. Also we need some method to prompt or maybe even automatically fix a wall that is drawn (at 39' 11.95" for example) to the nearest foot if it is really close. (2026-11-07)
- [x] Only layers assigned to the selected level should be shown / selectable. All other levels should be hidden / unselected / unselectable except when the layer is assigned to Global all layers. (2026-11-07)
- [x] Unable to copy and paste multiple windows at once... This should be possible not only with windows, but also with any type of object. (2026-11-07)
- [x] Unable to set custom heights for walls, either with rectangular walls or with sloped walls. (2026-11-07)
- [x] Instead of being hardcoded in, default window and door sizes should have a setting so that a user can set it easily. (2026-11-07)
- [x] Not all tools have use hints in the bottom bar. Add them for tools that don't have them. (2026-11-07)
- [x] Verified that all object types have a unique ID, and if not, then added unique IDs to all object types. We already have a function to do this. Also made sure that all object types use the same ID format. The format generated by the function should be the same as that used by Sweet Home 3d. (2026-11-05)
- [x] Phase 4 room holes: stair-derived floor openings (`Room.holes`, regenerated from the stair so they follow moves/edits/deletes), even-odd rendering, optional lower-ceiling cut setting, persistence by source link, and `tests/test_room_holes.py` (2026-11-04).
- [x] Dimension chain tool: live measurement preview while placing points, double-click a segment (select tool) to type an exact length (later points slide along the baseline), dragging chain points now snaps to features (intermediate points are constrained to the baseline), and a 70+ case test suite in `tests/test_dimension_chain_tool.py` (2026-11-04).
- [x] Fixed dimension chains: feature-snapped clicks (endpoint, midpoint, wall centerline/edge, face flush) now add points to the current chain (generic grid/angle/axis snaps and unsnapped clicks off the baseline set the offset), and double-click on a wall or room edge creates a chain for it (2026-11-04).
- [x] Continuous Dimension Chains partially implemented (Continuous aligned dimension strings with summary dimension) & Leader Callout Arrows (2026-11-01).
- [x] Blueprint tracing, calibration wizard & straightening transform (SH3D parity Phase 2): `File > Import Blueprint…` adds a PNG/JPG underlay, two-click calibration with real-distance entry (ft/in, mm, cm, m), interactive 3D perspective homography and paper curvature / edge-bow straightening tool with corner & edge handles, per-blueprint visibility/lock/opacity/rotation/move/remove controls in the Layers panel, undo/redo, and images embedded in saved projects (2026-10-31).
- [x] Edge-to-Edge Wall Snapping (SH3D parity Phase 1): face-flush/abutting snaps for walls of different thickness with cyan/orange guides, snapping now considers committed walls, and mixed-thickness corner joins are filled (2026-10-13).
- [x] SweetHome3D 2D feature parity gap analysis and ranked roadmap (deliverable: `docs/sh3d_2d_parity.md` and updated `TODO.md`) (2026-10-10).
- [x] Added 2D & 3D stair railings to all stair types (straight, L-shaped, U-shaped switchback, winders, spiral) with left/right toggles, rail height, and 2D plan rendering (2026-10-10).
- [x] Roof and overhang tools work with angled walls (sloped-top walls with `height != height_at_end`): eave planes calculate exact along-eave slope gradient `g = (z_end - z_start)/length` and sloping ridges (2026-10-10).
- [x] Roof and overhang tools work with walls on different levels: each eave starts at wall top elevation (`level.elevation + wall.height`), and asymmetric ridges shift automatically to plane intersection (2026-10-10).
- [x] Roof and overhang tools work with 0 wall thickness and correctly measure overhang from exterior wall face (`centerline + wall.width/2`), while strictly degrading to centerline math for 0-thickness walls (2026-10-10).
- [x] Reorganized roof engine into `src/EstiSketch/` (`models/roof.py`, `geometry/roof_solver.py`, `ui/properties_panel.py`) with backwards-compatibility shims at root `src/` (2026-10-10).
- [x] Added SweetHome3D-style upright labels via a shared `upright_angle` helper: wall, live-drawing, radius, arc, door and window labels follow the wall angle and flip when upside down (vertical text reads bottom-to-top) (2026-10-10).
- [x] Added door and window placement ghosts: a 40% opacity preview of the real symbol follows the cursor along walls, using the same hit-test as the click (shared `_locate_on_wall`), clamped inside the wall and hidden on locked layers (2026-10-10).
- [x] Added winder stairs for L-shaped stairs: "Winders" control in the stair properties dock (0 = flat landing, 2-5 = pie-shaped treads) with step numbering, hit-testing, and persistence of winder/turn/landing fields in project files (2026-10-10).
- [x] Fixed importing from SH3D: connected walls are now properly grouped into wall sets with snapped joints and loop closures, enabling Cairo miter joins across all connected walls and loop corners, and added support for curved walls via `arcExtent` (2026-10-10).
- [x] Fixed auto-generated rooms for curved walls: rooms created from closed loops containing curved walls now sample points along the arc, allowing rooms to follow wall curvature accurately, correctly detecting clicks in curved wall bulges, and supporting 2-wall curved room loops (2026-10-10).
- [x] Streamlined pitch spinners in Roof Properties Dock (consolidated redundant spinners into a single pitch control with dual-pitch mode and clean read-only slope takeoff rows), updated live 3D surface area and canvas annotations immediately on pitch adjustment, and ensured triangular and equal-sided polygons with hip roofs generate 0 ridge lines with all hips meeting at a single apex. (2026-10-05)
- [x] Refactored and implemented unified 3D roof geometry engine supporting both auto-generated and manually edited roofs via functional mathematical pipeline, variable eave overhang offsetting, analytical asymmetric pitch solving, algebraic 3-plane junction solving, and Phase 4 headless invariant test suite. (2026-10-05)
- [x] Complex roof auto-generation for L-shaped, T-shaped, and multisided homes: auto-generates dual/intersecting ridges, valleys from ridge intersection to inside corners/overhang, hips from ridge intersection through outside corner to overhang, rakes/eaves at wing ends (supporting both gable and hip treatments), straight skeleton solver for multisided convex roofs, smart wall marking inference, and dynamic recalculation on overhang adjustment. (2026-10-03)
- [x] After marking walls and then auto generating a gable roof, ridge line does not extend or retract to follow overhang when overhang size is edited. (2026-09-29)
- [x] Edited ridgelines are not persistent after auto generating a roof. Added click-and-drag ridge recalculation of side pitches, and property dock controls to adjust individual pitches which reposition the ridge. (2026-09-29)
- [x] Does not seem to be any way to set different pitches for different parts of the roof anywhere in the GUI, and I don't see a way to manually edit pitches at all. (2026-09-29)
- [x] Fixed GUI pitch editing: added Pitch Mode selector (Uniform vs Asymmetric Dual Pitch), per-side pitch spin buttons, and interactive individual slope facet list in Roof Properties Dock (2026-09-29)
- [x] Fixed ridgeline drag persistence and bi-directional pitch recalculation: dragging ridge lines persists coordinates and updates side pitches; adjusting side pitches moves the ridge line (2026-09-29)
- [x] Fixed gable ridge line overhang tracking: ridge lines now dynamically extend or retract when overhang distance is edited (2026-09-29)
- [x] Roof components (ridges, valleys, hips, rakes, eaves, tie-ins, and multi-plane facets) (2026-09-29)
- [x] Roof design - Complex roof shapes (manual line sketch, topology cleaning, multi-plane 3D geometry) (2026-09-29)
- [x] Asymmetrical roof pitches & per-edge pitch overrides (2026-09-29)
- [x] Added Angled walls (one side taller than the other for sloped ceilings) (2026-08-10)
- [x] Fixed room selection indicator (fill highlight, outline, vertex handles) and full room deletion (2026-08-11)
- [x] Stairs now appear in the Layers Panel with other objects (2026-02-01)
- [x] Stair total rise now auto-recalculates based on floor-to-floor height (if floor-to-floor height is changed) (2026-02-01)
- [x] Added basic editing capabilities to stairs (move, resize, rotate, etc.) (2026-02-01)
- [x] Fixed Initial Steps Value (2026-02-01)
- [x] Selecting L-shaped stairs on the second flight now works (2026-01-25)
- [x] Adjusting the value of steps(1st flight) on multi-flight stairs now produces a visible change (2026-01-25)
- [x] Added support for U-shaped and Spiral stairs (2026-01-25)
- [x] Added L-shaped stair type with dedicated rendering and property controls (2026-01-25)
- [x] Added initial basic stair tool (supports straight stairs) (2026-01-25)

### v0.3.0-alpha (2026-01-25)

- [x] Added footing and slab properties to Wall and Room data models (2026-01-25)
- [x] Implemented footer rendering with smart corner joining and extensions (2026-01-25)
- [x] Implemented slab rendering with concrete hatching (2026-01-25)
- [x] Added 'Symbolic' wall option for footer-only display (2026-01-25)
- [x] Added RoomPropertiesWidget to edit slab settings (2026-01-25)
- [x] Refactored 'Basic' toolset to 'Main' and merge Foundation tools (2026-01-25)
- [x] Update serialization for new properties (2026-01-25)
- [x] Fix footer rendering offset and remove miter lines (2026-01-25)
- [x] Refactored sidebar to always show Layers on top with Properties below. Added resizable paned split, empty state for no selection, and persist panel sizes between restarts. (2026-01-24)
- [x] Added object list per layer in the layers panel. (2026-01-18)
- [x] When a layer is selected, it and the layers above are set to 100% opacity and the layers below are set to 25% opacity. (2026-01-18)
- [x] Objects can no longer be placed or edited on a locked layer. (2026-01-18)
- [x] Implemented roof design - Complex roof shapes, manual line sketching (Shift+L), topology cleaning, and multi-plane 3D geometry (2026-02-01)
- [x] Implemented asymmetric roof pitch calculations, per-plane facet slope solving, and line endpoint dragging (2026-02-01)
- [x] Fixed wall loops are not always mitered correctly between the last and first wall and the issue is not fixed by joining the walls or joining connected walls. (2026-01-18)
- [x] Implemented custom roof pitches (editable pitch, overhang, material) (2026-01-18)
- [x] Added tool hint for the roof design tool (2026-01-15)
- [x] Added shift + R as shortcut for roof design tool (2026-01-15)
- [x] Added smart inference for roof design only requires 2 walls to be marked to create a gable roof (2026-01-15)
- [x] Added visual separator between dynamic tool buttons and static zoom controls (2026-01-15)
- [x] Properties panel now automatically hides when selection is cleared (2026-01-15)
- [x] Toolset switching now clears selection, closes properties panel, and resets to first tool in set (2026-01-15)
- [x] Properties panel now starts minimized on application launch (2026-01-15)
- [x] Implemented roof design - Gable roofs (basic implementation complete) (2026-01-15)
- [x] Added **Toolset Selector** - dropdown in toolbar to switch between tool categories: Basic, Annotation, Foundation, Roof, Interior Design (2026-01-14)
- [x] Added ability to edit curved walls via click and drag or by using the properties panel (radius, arc length, etc.) (2026-01-14)
- [x] Added right-click context menu options to convert between curved and straight walls (2026-01-14)
- [x] Fixed windows and doors are now drawn tangent to the curve on curved walls. (2026-01-13)
- [x] Added **Curved Walls** feature - integrated into wall tool, press Shift+C after 2nd point to create 3-point arc walls with live preview and radius display (2026-01-13)
- [x] Fixed rendering artifact where circles/arcs displayed unwanted lines to dimensions (2026-01-13)
- [x] Fixed when multiple objects of different types are selected, the properties panel now enables all applicable tabs. (2026-01-12)
- [x] Added polyline tab to properties panel (2026-01-12)
- [x] Added context-aware tool usage hints to the status bar (2026-01-09)
- [x] Added "dirty" indicator to the left side of the status bar (green circle when clean, red circle when dirty) (2026-01-09)
- [x] Fixed dimension moving - when you try to move the dimension it no longer resets the dimension to the original angle and length (2026-01-09)
- [x] Added Tab-to-cycle selection for overlapping objects - press Tab to cycle through objects at mouse position (2026-01-08)
- [x] Editing an arc endpoint, the radius now changes only as required to maintain the same distance between the arc peak and a straight line between the endpoints. (2026-01-08)
- [x] Fixed arc mid handle editing - endpoints now stay fixed while radius changes (2026-01-08)
- [x] Fixed circle/arc dragging - objects can now be moved by dragging (2026-01-08)
- [x] Fixed arc endpoint editing to adjust radius instead of rotating along arc (2026-01-08)
- [x] Added live dimensions for arc span creation (first step) (2026-01-08)
- [x] Corrected arc dimension orientation (2026-01-05)
- [x] Fixed missing live dimensions during circle/arc editing (2026-01-05)
- [x] Fixed selection state visual loss during handle dragging (2026-01-05)
- [x] Added support for editing circle and arc dimensions (change radius) (2026-01-05)
- [x] Added circle and arc tab to properties panel (2026-01-05)
- [x] Added live dimensions for circle and arc objects while drawing (2026-01-05)
- [x] Fixed NameError when drawing circle and arc objects (2026-01-05)
- [x] Added Circles/Arcs drawing tools (2026-01-03)
- [x] Added "Default Level Height" setting to Settings Dialog and Config (2026-01-03)
- [x] Added support for changing the elevation of a level (Level Manager UI update) (2026-01-03)
- [x] Fixed wall loop closure to correctly miter join the end with the start (2026-01-03)
- [x] Fixed wall line thickness scaling when zooming (2026-01-03)
- [x] Fixed manual dimension adjustment to snap to wall face corners (refined) (2026-01-03)
- [x] Fixed mirrored dimension not updating to opposite wall face (2026-01-03)
- [x] Fixed auto-dimension alignment to snap to wall edges instead of centerlines (2026-01-03)
- [x] Creating a text object now makes the canvas dirty (2026-01-03)
- [x] Application window now correctly maximizes on startup if configured (2026-01-03)
- [x] Sidebar now correctly collapses by default on startup (2026-01-03)
- [x] Fixed issue where side panel was too needy (pops out when anything is selected event when we've clicked on the toggle to hide it) (2025-12-25)
- [x] Added support for multiple story/floor levels (2025-12-25)
- [x] Implemented a basic Layers system (2025-12-25)
- [x] Add right click menu option to mirror offset of dimension to other side of dimension line (2025-12-25)
- [x] Allow adding points to an existing room - double-click on edge to insert (2025-12-25)
- [x] Allow moving an entire room (dragging from inside the room) (2025-12-25)
- [x] Fixed snapping to work in multiple directions at the same time (e.g. horizontal and vertical) also, end points should snap to other end points of lines and when directly above/below or left or right of any other point (2025-12-25)
- [x] Polylines are now editable (segments moved, endpoints repositioned) (2025-12-25)
- [x] Rooms no longer closed with duplicate point - only unique vertices stored (2025-12-25)
- [x] Add Ctrl+A to select all objects (2025-12-25)
- [x] Dimensions can now be moved and edited - implemented dimension dragging and editing (2025-12-25)
- [x] Room points can now be moved (dragged) - implemented vertex dragging (2025-12-25)
- [x] Improved snapping is too course (the snapping "band" is too large) (2025-12-25)
- [x] Fixed Walls etc. use snapping even when it is disabled in the settings (2025-12-25)
- [x] Right click menu should not show anything when no object is selected unless the clipboard is not empty (and then it should show "Paste" option for now) (2025-12-25)
- [x] Fixed text object rendering bug caused by Cairo context corruption (2025-12-24)
- [x] Fixed "Separate Walls" - now separates selected walls into individual sets (2025-12-24)
- [x] Fixed box selection interference when moving text objects (2025-12-24)
- [x] Walls are now draggable with connected walls moving together (2025-12-24)
- [x] Refactor the Canvas to a more modular structure (2025-12-24)
- [x] Add Copy / Cut / Paste to the right click menu (2025-12-18)
- [x] Added Cut, Copy, Paste functionality (2025-12-18)
- [x] Fixed changing wall height from properties dock is not persistent (2025-12-11)
- [x] Implement multi-door object editing (with properties dock) (2025-12-11)
- [x] Implement multi-window object editing (with properties dock) (2025-12-11)
- [x] Implement multi-wall object editing (with properties dock) (2025-12-11)
- [x] Implement Dimension Tool (with auto-dimensioning) (2025-12-07)
- [x] Implement Multi-Text object editing (with properties dock) (2025-12-07)
- [x] Enable changing text color (2025-12-07)

*Last updated: 2026-12-11*