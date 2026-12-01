# TODO / Backlog

> See [docs/unified_master_plan.md](docs/unified_master_plan.md) for the canonical product roadmap, Free/Pro/AI tier boundaries, codebase audit, and release stages (Stages 1–6).

## 🚀 Stage 1 — v1.0 Free Public Launch (Complete)
*All Stage 1 items are implemented and verified! Proceed to Stage 2 (`v1.0 Pro Commercial Launch`) below.*

## 💰 Stage 2 — v1.0 Pro Commercial Launch
*Goal: Separate existing Pro features into the private `estisketch-pro` plugin repository and launch the $99–$149 one-time Pro edition (waste-optimized takeoffs, bid pricing, PDF plan sets, DXF/Excel exports).*
- [ ] **Open-Core Plugin Host API & `.esk` Extension Passthrough (`EstiSketch` public MIT repo):** Build `src/EstiSketch/plugins/` (`PluginContext`, `estisketch.plugins` entry-point & user plugin folder discovery, menu/action/toolbar/dock/exporter registration hooks) and non-destructive `extensions/<plugin_id>/` passthrough in `esk_archive.py` / `project_io.py`.
- [ ] **Decouple & Separate Existing Pro Modules into Private `estisketch-pro` Repo:**
  - Extract shared Free helpers out of Pro packages: `resolve_stroke_width` (`Printing/print_settings.py` → `Canvas/stroke_utils.py`), `_print_state` & `content_bounds` (`Printing/print_renderer.py` → `Canvas/export_bounds.py`), and replace `format_ft_in` in `Dialogs/properties_dock.py` with `measurement_utils.py`.
  - Migrate `Takeoff/`, `TakeoffEngine/`, `Printing/`, `floor_plan_generator/`, and `Dialogs/{takeoff_dialog,estimate_materials,manage_materials,estimate_cost,floor_plan_generator_dialog}.py` (plus their unit tests & `reportlab` dependency) into the private `estisketch-pro` repository, wiring them back via `estisketch.plugins` hooks so public `EstiSketch` stays 100% clean MIT Free.
- [ ] (`estisketch-pro`) Consolidate `Takeoff/` (`building_takeoff.py`) and `TakeoffEngine/` into one canonical takeoff pipeline with lumber-waste cut-list minimization (`lumber.py`).
- [ ] (`estisketch-pro`) Cost, Labor & Markup Pricing Engine (replace `"Coming Soon"` stub in `estimate_cost.py` with editable unit costs, labor rates, waste/tax/overhead/markup rules, and contractor vs. client bid views).
- [ ] (`estisketch-pro`) DXF import and export (2D floor plan CAD interoperability).
- [ ] (`estisketch-pro`) Native Excel (`.xlsx`) BOM & Cost export (CSV/JSON takeoff & supplier quote CSV already exist).
- [ ] (`estisketch-pro`) Schedules & Drawing Tags (formal door/window/room/material schedule tables paired with plan tags `D1`, `W1` across 2D, PDF, DXF, and Excel; opening counts and fixture/material reports already exist).
- [ ] (`estisketch-pro`) Custom Wall Assemblies & Reusable Project Templates UI (save/load custom wall build-ups and prebuilt design templates; `floor_plan_generator/` & `examples/` already exist).
- [ ] (`estisketch-pro`) Offline-friendly Ed25519 license key verification & activation UI, Pro CI installers (bundling pinned `EstiSketch` + `estisketch-pro` for Windows/Linux), product website + Merchant of Record checkout (Lemon Squeezy / Paddle), and trade-focused YouTube walkthroughs.

## 🏗️ Stage 3 — v1.1 Pro Builder Expansion
*Goal: Free minor update for v1.0 Pro owners adding 1–4 unit light multi-family, core architectural/MEP elements, and Asset Library Phases A1–A3.*
- [ ] Light Multi-Family Mode (1–4 units: duplexes, triplexes, quadplexes with unit tagging, mirrored/linked unit layouts, and combined multi-unit framing, material, and cost takeoffs).
- [ ] Columns/Posts (rectangular, round, square) (Select an edge of a room and specify approximate spacing or number of posts/columns to auto-draw with even spacing; each post remains independently editable for location/size, plus constraints such as centering two posts on a door so moving one or the door moves the other automatically).
- [ ] Beams (load bearing, decorative, cantilever, etc.; specify material and dimensions or auto-calculate dimensions based on load).
- [ ] Ceiling types (per-room dropped, vaulted, cathedral 3D geometry & UI; `TAKEOFF_CEILING_TYPE` flat/vaulted and angled walls already exist).
- [ ] Railings/Guardrails (standalone deck, porch, and balcony guardrails; all stair railings in 2D/3D/takeoff already complete).
- [ ] Electrical symbols (outlets, switches, lights, panels).
- [ ] HVAC registers & controls (supply vents, returns, thermostats; major units `water_heater`, `furnace`, `air_conditioner` already exist).
- [ ] Wall cleanup (detect and merge/clean overlapping collinear walls).
- [ ] Auto-heal (detect and fix tiny gaps between near-miss wall endpoints).
- [ ] Automatic wall join improvements (3-way T-junctions and complex mixed-thickness joins; miter joins & face-flush snapping already exist).
- [ ] 3D Asset Library Phases A1–A3 (`docs/3d_asset_library_plan.md`: build `tools/asset_pipeline/`, `manifest.json` v2, expand core catalog from 46 to ~120–150 stylized models `< 10 MB`, auto-projected `"polylines"` 2D symbols, and upgrade `Dialogs/fixture_browser.py` with grid/2D/3D previews, tags, Favorites, and Recents).

## 🤖 Stage 4 — v1.2 Dual-Mode AI & Credit Add-On
*Goal: Local AI (0 credits, free with Pro) + optional Hosted Cloud AI credit packs.*
- [ ] Standardize `floor_plan_generator/` on a unified OpenAI-compatible / JSON-schema interface supporting single-family and paid 2–4 unit multi-family presets.
- [ ] In-App Guided Local AI Installer (detect RAM/GPU VRAM, recommend a quantized model, and automatically install/configure Ollama or `llama.cpp` with zero terminal commands).
- [ ] Hosted Cloud AI serverless backend, credit metering, and Merchant of Record credit-pack checkout (strictly optional; zero impact on offline drafting/export).

## ✨ Stage 5 — v1.3 Asset Ecosystem & Presentation Polish
*Goal: User-extensible 3D asset ecosystem (`A4–A5`), studio drafting/documentation polish, and codebase modularization.*
- [ ] 3D Asset Library Phases A4–A5 (`docs/3d_asset_library_plan.md`: 4-step `.glb`/`.obj` Import Wizard with zero Blender dependency + `.esk` asset embedding + `.esk-pack` Pack Manager & initial downloadable release packs).
- [ ] Dark mode toggle & UI/canvas Themes.
- [ ] Colors by layer.
- [ ] Line weights/types control on screen (10-category print line weights already complete in `Printing/print_settings.py`).
- [ ] 2D rendering styles (sketch, blueprint, presentation; 3D `Textured`/`Clay`/`Sketch`/`X-Ray` styles already complete).
- [ ] Ceiling texture patterns in 3D (deferred from 2D Phase 4).
- [ ] Saved named 3D camera views / perspectives (active camera/style state saves in `views.json` + 6 standard presets; add multi-bookmark UI).
- [ ] Vertical / angled 3D section cuts (slice through building; horizontal dollhouse level slicing & auto-hide roofs already complete).
- [ ] Photorealistic in-app 3D rendering polish (optional; real-time SSAO + one-click live Blender sync already complete).
- [ ] OBJ export for 3D models (if still desired alongside existing `.glb` export).
- [ ] Radial/diameter dimensions.
- [ ] Text styles (save and reuse formatting).
- [ ] Live associative dimension updates (live drawing preview & chain segment editing exist; link dimensions to walls).
- [ ] Moldings (crown, chair rail, selectable casing/baseboard profiles; 2D/3D/takeoff baseboards & 3D casings already exist).
- [ ] Backsplash patterns & wall tile layouts (floor tile patterns already complete).
- [ ] Volume calculations (footer concrete & excavation/cut-fill; slab & thickened-edge concrete volume already complete).
- [ ] Sheet management (multi-sheet index/organization; per-level & tiled sheets already exist).
- [ ] Title blocks (customizable templates & logos; editable title block already exists).
- [ ] Revision tracking.
- [ ] Custom drawing numbering schemes (`sheet_prefix` `A-1` & `R#C#` already exist).
- [ ] Detail libraries.
- [ ] Print layouts with multiple views.
- [ ] Favorites/palette (quick access to tools & fixtures).
- [ ] Global command/object search palette (`Ctrl+K`; Layers panel & Fixture browser search already exist).
- [ ] Inline modeless measurement input (type exact dimensions directly while drawing; `LengthInputDialog` & chain double-click already exist).
- [ ] Customizable UI.
- [ ] Parametric objects with general user-defined rules & constraints (doors/windows/stairs/roofs/cabinets are already parametric).
- [ ] Smart guides (equal-spacing / distribution suggestions; alignment, face-flush, & tangent guides already exist).
- [ ] Polar object snap tracking.
- [ ] Clean up and split oversized codebase modules (`Dialogs/properties_dock.py`, `Canvas/events_selection.py`, `Canvas/canvas_draw.py`, and legacy roof solver wrappers).

## ⚡ Stage 6 — v2.0 Paid Major Upgrade
*Goal: Foundational performance & structural upgrades (30–40% loyalty discount for v1.x owners).*
- [ ] Benchmark critical paths and selectively migrate hot 2D geometry, snapping, and file I/O paths to Rust.
- [ ] Multi-layer structural framing assemblies.
- [ ] Header sizes and controls autocalculation based on structural loads (span-table header sizing already exists in `TakeoffEngine/wall_framing.py`).
- [ ] Expanded IRC/IBC code compliance checking (11 architectural layout checks already complete in `geometry/design_checks.py`).
- [ ] Artificial interior 3D lighting (sun position, north azimuth, PCF shadows, and SSAO already complete).
- [ ] Advanced roof join tools.
- [ ] Native macOS packaging & notarization (contingent on Windows Pro revenue).

## ⚪ Deferred / Out-of-Scope (Beyond v1.x 1–4 Unit Residential Guardrail)
*Explicitly parked to keep EstiSketch fast, focused, and free of enterprise/civil bloat.*
- [ ] Structural analysis (FEA, loads, stresses), Material properties database (steel, concrete, wood), Full structural load calculations, Stress/strain analysis.
- [ ] Energy analysis (Manual J heating/cooling loads), Circuit calculations (electrical), Pipe routing (plumbing), Duct design (HVAC).
- [ ] Site plans (property boundaries), Terrain modeling (contours, slopes), Landscaping (trees, plants, hardscape), Parking/driveways, Fencing, Pools/water features, Grading (elevation changes).
- [ ] Heavy / proprietary CAD-BIM formats: DWG import & export, IFC import & export (BIM), SketchUp (`.skp`) import, CSV data import.
- [ ] External community forum & non-marketing video tutorials.

## 🐛 Known Bugs / FIXMEs
*No known open bugs tracked right now.*

## Done ✅ (latest first)
### Versioning Guidelines & 20 Progressive QA House Plans (2026-11-30)
- [x] Added mandatory **Release & Installer Build Versioning** policy to `AGENTS.md` (Section 6), requiring version increments prior to every installer/package build across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, and `construct.yaml` enforced by `packaging/qa_packaging.py --preflight`.
- [x] Created 20 progressive QA house plans (`.esk` archives + detailed step-by-step manual drawing guides + `README.md`) in `qa_test_plans/` (`builder_helpers.py`, `plans_simple.py`, `plans_complex.py`, `generate_qa_plans.py`) covering simple cabins, bisecting walls, garages/slabs, L/U/T footprints, curved walls & windows, sloped walls, 2- and 3-story stairs (straight, L-shaped, U-shaped, 3-winder, stacked spiral), double-height floor openings, dual roofs, layers, and groups; verified all 20 plans load, render, pass zero-error `validate_project_layout_detailed`, and build 3D `SceneIR` via `tests/test_qa_plans.py`.

### Wall Ray-Target Snapping & Object-to-Object Fixture Snapping (2026-11-30)
- [x] Fixed wall drawing and single-endpoint editing losing 90°/angle snapping when approaching a target wall (`snapping_manager.py`, `Canvas/events_wall.py`, `Canvas/events_edit.py`): added `SnappingManager.snap_ray_to_walls()` so active orthogonal/angle/perpendicular rays intersect straight and curved target walls (centerline, on-ray midpoint, or face edge) while preserving the snapped ray direction, ignoring self-intersections inside the starting wall's thickness, and keeping exact endpoint snaps highest priority; verified with `tests/test_wall_length_snapping.py`.
- [x] Added object-to-object fixture & cabinet snapping during placement and moving (`fixtures_catalog.py`, `Canvas/events_fixture.py`, `Canvas/events_edit.py`, `Canvas/events_selection.py`, `Canvas/render_fixtures.py`, `View3D/editor.py`): implemented `snap_fixture_to_fixtures()` with Z-band filtering (separating base cabinets, upper cabinets, and countertop fixtures), wall-tangent side abutment when wall-snapped, freestanding side/back/front abutment with flush edge alignment, SAT overlap rejection, cyan seam highlight guide (`fixture_snap_guide`) in 2D canvas, single- and multi-fixture 2D drag snapping, and 3D `Editor3DController` fixture-move snapping; verified with `tests/test_fixtures_and_cabinetry.py`.

### Open-Core Plugin Architecture Plan Update (2026-11-29)
- [x] Updated [docs/unified_master_plan.md](docs/unified_master_plan.md) and `TODO.md` (Stage 2) to adopt the two-repo Open-Core model (`EstiSketch` public MIT core + `estisketch-pro` private commercial plugin) and documented the decoupling & migration plan for existing Pro modules (`Takeoff/`, `TakeoffEngine/`, `Printing/`, `floor_plan_generator/`, and their Pro dialogs).

### Bug Fix — Wall Selection & Shift-Click Jumping Around Rooms (2026-11-29)
- [x] Fixed walls jumping onto nearby room corners on single click or Shift-click multi-selection (`Canvas/canvas_events.py`, `Canvas/events_selection.py`, `Canvas/events_edit.py`, `bug_report.py`): added a 4 px click-vs-drag threshold (`DRAG_THRESHOLD_PX`) before snapping/translating in single-wall, wall-handle, multi-object, room, and group drags; skipped drag/handle initiation when Shift-clicking an item (`SHIFT_MASK`); gated undo snapshots on actual drag movement; and unwrapped dict-formatted `selected_items` in bug-report diagnostics; verified with `tests/test_selection_click_no_jump.py`.

### Bug Fix — Door & Window Persistence / 3D Visibility Across Undo/Redo (2026-11-28)
- [x] Fixed doors & windows vanishing from 3D and saving with `<WallReference set_index="-1" wall_index="-1" />` (`Canvas/canvas_state.py`, `project_io.py`, `scene_ir/parsed.py`): switched `save_state()` and `restore_state()` to a single shared `copy.deepcopy(state)` memo pass so `(wall, opening, ratio)` tuples keep live `Wall` object identity across Undo/Redo, added `_rebind_opening_walls()` recovery on state restore, and added `wall.identifier` (`wall_id`) fallback mapping in `project_io.py` and `scene_ir/parsed.py`; verified with `tests/test_opening_wall_identity_undo.py`.

### Stage 1 — In-App Bug Reporter & End-to-End Packaging QA (2026-11-28)
- [x] Added In-App Bug Reporter (`bug_report.py`, `bug_report_capture.py`, `Dialogs/bug_report_dialog.py`, `file_menu.py`, `Dialogs/help_dialog.py`, `main.py`): automatically captures current view (`2d` Cairo viewport, `3d` EGL snapshot, or `split` side-by-side composite), gathers system/canvas/levels/layers/object counts/selection/sanitized settings diagnostics, lets users preview & recapture screenshot, copy GitHub-ready Markdown, open GitHub Issues, or export an atomic `.zip` bug bundle (with optional `project.esk`); verified with `tests/test_bug_report.py`.
- [x] Added End-to-End `v1.0 Free` Packaging Fixes & QA Script (`packaging/qa_packaging.py`, `pyproject.toml`, `packaging/estisketch.spec`, `packaging/build_windows_installer.ps1`, `conda-recipe/bld.bat`, `conda-recipe/meta.yaml`, `sample_projects.py`, `.github/workflows/release.yml`): bundled `assets_3d/` and `examples/` across PyInstaller, setuptools, Conda/Constructor, and `.deb`, added `<sys.prefix>/share/estisketch/examples` discovery, fixed Windows `rust/` staging and hardcoded workflow version checks, and built `packaging/qa_packaging.py` for preflight, `.deb` extraction smoke testing, AppImage verification, and Windows installer validation; verified with `tests/test_packaging_qa.py` and `python3 packaging/qa_packaging.py --preflight --deb --cleanup`.

### Stage 1 — Sweet Home 3D (.sh3d) Export & Importer Upgrade (2026-11-28)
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
- [x] Created [docs/unified_master_plan.md](docs/unified_master_plan.md) unifying the Monetization Roadmap, 3D Asset Library Plan, Native 3D/Blender/SH3D specs, and backlog audit, and aligned `TODO.md` to Stages 1–6.
- [x] Checked off 6 previously completed backlog items verified against the codebase: automatic room area calculations (`geometry/room_holes.py`, `Takeoff/building_takeoff.py`), basic 3D modeling/view (`View3D/`, `rust/crates/estisketch_3d_core`), 3D orbit & walkthrough navigation (`estisketch_3d_gl/src/camera.rs`), 3D material textures (`estisketch_3d_gl/src/shaders.rs`), scaled/tiled PDF export (`Printing/print_renderer.py`), and living/bedroom/dining/office furniture library (`fixtures_catalog.py`, `estisketch_3d_core/src/fixtures.rs`).

### High Priority Feature Completion (2026-11-27)
- [x] Added Primary Suite Direct Access architectural layout check (`geometry/design_checks.py`, `floor_plan_generator/builder.py`): enforced that any primary/master/en-suite bathroom must have a direct door, pocket door, or >=30" open passage to a primary/master bedroom on the same level (`primary_bath_access_violations`, `"Primary Suite Access"` category in `LayoutChecksDialog`), and updated `floor_plan_generator` so generated plans with a primary bath place it adjacent to `Primary Bedroom` with an en-suite door across all 1-story/2-story, open/traditional, and seed-varied layouts; verified with `tests/test_design_checks.py` and `tests/test_floor_plan_generator.py`.
- [x] Auto-populate Multi-Option / Multi-Style Floor Plan Generator (`floor_plan_generator/` `{specs,styles,builder}.py`, `Dialogs/floor_plan_generator_dialog.py`, `file_menu.py`, `main.py`): added headless parametric generator supporting 1–5 bedrooms, 1.0–3.5 baths, 1–2 stories, 0–3 car garages, strict proportional `[min_sqft, max_sqft]` range solving across both 1-story rectangular/L-shaped and 2-story layouts, optional office/dining/laundry, a Layout Concept selector (`Style Default`, `Open Floor Plan` with minimal/zero hallways and open foyer/loft, `Traditional (Divided)`), 6 architectural styles (`craftsman`, `modern`, `victorian`, `ranch`, `colonial`, `farmhouse`), and 4 seed-varied layout variants (`Classic Wing`, `Split-Suite`, `L-Shaped Courtyard`, `Front-Kitchen Open`) with hard caps (`MAX_STYLES=4`, `MAX_OPTIONS_PER_STYLE=4`, `MAX_TOTAL_PLANS=12`), Cairo 2D preview cards with Level 1/2 toggle, bidirectional Min/Max Sq Ft synchronization + out-of-range guidance, debounced auto-refresh when any option changes, a `"Refresh / New Plans"` button for generating fresh seed variations, one-click `"Load Into Editor"` for modification, and `"Load & Save As New Project..."`; verified with `tests/test_floor_plan_generator.py`.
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
### Printing Suite Completion (2026-11-26)
- [x] Real printer support (`Printing/gtk_printer.py`, `Printing/print_dialog.py`): added `"Print..."` button backed by `Gtk.PrintOperation` (`Gtk.Unit.POINTS`, full-page rendering), standard + custom `Gtk.PaperSize` mapping for all 14 paper/plotter sizes (Letter through Arch E / ANSI E), zero hardware margins, and `print_renderer.render_page` reuse; unit-tested with `tests/test_printing.py` (hardware/plotter output ready for manual printer verification) (2026-11-26).
- [x] Print tiling (`Printing/print_settings.py`, `Printing/print_renderer.py`, `Printing/print_dialog.py`): added fixed-scale multi-page tiling with configurable overlap, dashed trim & crosshair registration marks, `R#C#` sheet numbering/badges, multi-tile PDF/SVG export, and interactive clickable `Tile Grid` overview preview; tests in `tests/test_printing.py` (2026-11-26).
- [x] Print line weights (`Printing/print_settings.py`, `Printing/print_renderer.py`, `Printing/print_dialog.py`, `Canvas/*`): added `LineWeights` (10 object categories in pt, global multiplier, `Standard AIA` / `Fine` / `Bold` / `Legacy Uniform` / `Custom` presets), `resolve_stroke_width` wired across 2D renderers for `printing=True` while keeping screen behavior and structural wall thicknesses intact, plus the `Line Weights` tab in `PrintDialog`; tests in `tests/test_printing.py` (2026-11-26).
### Code Quality & Tooling (2026-11-26)
- [x] Added Section 7 (`Rust Coding Guidelines`) and mandatory native extension rebuild/staging verification rules (`cargo fmt`, `cargo clippy`, `cargo test`, and `packaging/build_native_3d.py` for immediate testing after Rust changes) to `AGENTS.md` (2026-11-26).
- [x] Cleared all Pyrefly diagnostics across `src/EstiSketch/` (196 errors and 58 warnings down to 0/0): added `ArcOpeningCutout` `TypedDict` in `geometry/arc_wall.py`, aligned `CanvasArea` and mixin attribute annotations (`CanvasDrawMixin`, `CanvasEventsMixin`, `CanvasSelectionMixin`, `CanvasToolMixin`, `CanvasToolsMixin`, `CanvasWallMixin`), fixed `NameError` shortcut calls (`_open_fixture_browser` / `_open_kitchen_layout_dialog`) and `on_status_update` annotation in `main.py`, added null/bounds narrowing across `Canvas/`, `Dialogs/takeoff_dialog.py`, `TakeoffEngine/`, `Takeoff/framing_takeoff.py`, `geometry/roof_solver.py`, and `blender_bridge/estisketch_to_hb5.py`, typed `fixtures_catalog.py` builders as `List[Fixture]`, and removed redundant `int`/`bool`/`str` conversions (2026-11-26).
- [x] Updated `AGENTS.md` to require logging all completed fixes/features in `TODO.md` under `## Done ✅` and to forbid `Any` type hints unless no other single correct type hint exists (2026-11-26).
### Bug fixes (2026-11-26)
- [x] Expanded architectural layout checks (`geometry/design_checks.py`) and demo houses (`examples/demo_houses/generate_demo_houses.py` + regenerated XMLs): added pocket door cavity clearance (`pocket_door_violations`), bathroom door ingress/egress and toilet front clearance (`bathroom_clearance_violations`), sink/vanity front clearance (`sink_and_vanity_clearance_violations`), bathtub drain-end plumbing-wall check (`bathtub_drain_wall_violations`), laundry appliance front door-opening clearance (`laundry_appliance_violations`), and corrected bi-fold orientation in `door_swing_polygon`; tests in `tests/test_design_checks.py` and `tests/test_demo_houses.py` (2026-11-26).
- [x] Pocket doors now reserve a total rough frame width of ``2 * callout + 2"`` (e.g., `6' 2"` for a `3' 0"` door): added `pocket_door_total_width` & `pocket_door_extents` and extended `resolve_opening_on_chain` (`geometry/wall_chain.py`), wired clamping into door placement/ghost/dragging (`Canvas/events_tools.py`, `Canvas/canvas_events.py`, `Canvas/events_edit.py`), drew the dashed pocket cavity frame (`Canvas/door_window_renderer.py`), added a Pocket Frame Width readout in `DoorPropertiesWidget` (`Dialogs/properties_dock.py`), and updated framing rough-opening counts & wall reports (`Takeoff/building_takeoff.py`); tests in `tests/test_wall_chain_openings.py` and `tests/test_wall_finishes.py` (2026-11-26).
- [x] Multi-object dragging (`Canvas/multi_move.py`, `Canvas/events_selection.py`, `Canvas/events_edit.py`, `Canvas/canvas_events.py`) now translates heterogeneous and multi-item selections together without collapsing selection on press, double-moving hosted openings/room vertices, or losing connected adjoining wall joints; tests in `tests/test_multi_object_move.py` (2026-11-26).
- [x] Asymmetric roof pitch settings now move the ridge cleanly across rectangular gables (including reordered or split eaves), rectangular/square hip roofs (weighted straight-skeleton wavefront), L-shaped, and T-shaped roofs even when custom/edited roof lines exist (`Canvas/complex_roof.py`, `Canvas/events_roof.py`, `Canvas/roof_solver.py`, `Dialogs/properties_dock.py`, `Canvas/canvas_draw.py`); tests in `tests/test_roof_solver.py` (2026-11-26).
- [x] Double-clicking inside any closed wall loop now reliably creates a room to the interior wall faces across single/multi wall sets, split walls, and interior partition T-junctions without duplicating manually finalized rooms (`geometry/room_loop.py`, `Canvas/canvas_geometry.py`, `Canvas/events_room.py`); tests in `tests/test_room_inner_polygon.py` (2026-11-26).
- [x] Takeoff now splits opening deductions across all overlapped collinear walls (`opening_chain_overlaps` in `geometry/wall_chain.py`, used by `extract_walls_from_canvas`, `generate_sheathing_report`, and `extract_wall_finishes` in `Takeoff/building_takeoff.py`) so sheathing, wall finishes, and baseboards deduct only each wall's overlapped width/area without double-counting host opening inventory or framing studs; tests in `tests/test_wall_chain_openings.py` and `tests/test_wall_finishes.py` (2026-11-26).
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
- [x] Architectural Fixtures, Cabinetry, Countertops & Appliances (SH3D parity Phase 5): Added 30-symbol procedural `Fixture` catalog (`fixtures_catalog.py`, `components.py`) covering kitchen base/upper/tall/corner cabinets, bath vanities & plumbing fixtures (toilets, sinks, bathtubs, showers, W/D), major appliances, and HVAC/utility units; 3-pass AIA Cairo renderer (`render_fixtures.py`) with opaque base floor-pattern masking, overhung countertops, drop-in sinks/cooktops, and dashed uppers; surface mounting & elevation (`floor` vs `slab` `slab_thickness` auto-resolve); straight & arc wall snapping and 15°-snapped handle rotation; searchable `FixtureBrowserDialog`, 9-preset `KitchenLayoutDialog` (`one_wall`, `galley`, `l_shaped`, `u_shaped`, `g_shaped`, `peninsula`, `island`, `vanity_single`, `vanity_double`), and 2-click `draw_cabinet_run` tool producing individually-editable `Fixture` items; Properties dock tab, Layers panel filtering/badges, `<Fixtures>` XML save/load, and material takeoff / supplier quotes (`extract_fixtures_takeoff`, countertop sq ft + waste, linear feet of cabinets, fixture counts) (2026-11-23).
- [x] Arc wall snapping & tangent cuts (SH3D parity Phase 1): added pure-Python [arc_wall.py](file:///home/andrew/Documents/Python_Projects/EstiSketch/src/EstiSketch/geometry/arc_wall.py) geometry helpers; `SnappingManager` support for curved-wall true arc midpoints, concentric face edges, line-arc & arc-arc intersections, tangent-from-point & tangent-continuation snapping (with cyan guide in `draw_snap_indicator`), and radial perpendicular snapping; fixed CW & 0/2π seam placement & dragging in `_locate_on_wall` / `dragging_door_window`; added annular-sector + radial-jamb tangent cutouts in `_draw_opening_cutout` and curved per-side wall finish/baseboard arcs in `_draw_wall_side_accents`; tests in `tests/test_arc_wall_snapping_and_cuts.py` (2026-11-23)
- [x] Manual Floor Opening tool (Phase 4 Room Cutouts follow-up): added first-class `FloorOpening` component (`opening`, `atrium`, `lightwell`, `courtyard`, `elevator`, `shaft`, `double_height`), ear-clip triangulation & concave/convex clipping in `geometry/room_holes.py` (`compute_opening_holes`, `triangulate_polygon`, `sync_stair_holes`), toolbar button (`O`) + hints + rubber-band polygon tool (`Canvas/events_room.py`), selection/vertex/drag/group/undo-redo integration, architectural X-cross + label rendering (`draw_floor_openings`), `FloorOpeningPropertiesWidget` (including `ceiling_only` toggle), `LayersPanel` Objects explorer integration, `<FloorOpenings>` XML persistence, and tests in `tests/test_floor_openings.py` (2026-11-23)
- [x] Per-side wall finishes & baseboards (SH3D parity Phase 4): added `left_finish`/`right_finish`, `left_color`/`right_color`, and `left_baseboard`/`right_baseboard` on `Wall`, 2D side color & baseboard trim indicators in `draw_walls`, `WallPropertiesWidget` controls + Swap Left/Right, XML persistence, `extract_wall_finishes` / `generate_wall_finish_report` + supplier quote lines, and tests in `tests/test_wall_finishes.py` (2026-11-23)
- [x] Floor texture patterns (SH3D parity Phase 4): pure-Cairo procedural fills (`Canvas/floor_patterns.py`) for wood plank, LVP/laminate plank, herringbone, chevron wood, tile grids (12"/18"/24"), 1/2 & 1/3 offset tile, hexagon & basketweave tile, plush & Berber weave carpet, and concrete stipple with per-room pattern rotation & scale, hole-clipped rendering in `draw_rooms`, `RoomPropertiesWidget` controls, XML persistence, and tests in `tests/test_floor_patterns.py` (ceiling patterns deferred to 3D) (2026-11-23)
- [x] Level onion-skinning ghosting (SH3D parity Phase 6): `ghost_level_id` (`Off` / `Below (N-1)` / `Above (N+1)` / explicit level) & `ghost_opacity` (default 0.25) on `CanvasArea`, muted background render pass (`draw_ghost_level`, excluded from print/PDF/SVG), Ghost dropdown + opacity slider in `LayersPanel`, and XML persistence; tests in `tests/test_level_ghosting.py` (2026-11-23)
- [x] Compass rose / north azimuth (SH3D parity Phase 6): `canvas.north_angle`, interactive draggable top-right compass overlay in `Canvas/compass.py` & `canvas_draw.py` (double-click resets to 0°), undo/redo & XML persistence, and North cell in the print/SVG title block; tests in `tests/test_compass_rose.py` & `tests/test_printing.py` (2026-11-23)
- [x] Print settings dirty state: `PrintDialog` now checks for changed settings on close and invokes `on_settings_changed` to mark the project dirty in `main.py`; tested in `tests/test_printing.py` (2026-11-23)
- [x] Scaled Vector SVG Export (SH3D parity Phase 7): added `export_svg` in `Printing/print_renderer.py` using `cairo.SVGSurface` (point physical units, single-level or per-level named files, reusing `render_page` scales and title blocks), "Export SVG..." button in `PrintDialog`, updated File menu label, and tests in `tests/test_printing.py` (2026-11-23)
- [x] Room area takeoff follow-ups: added `FLOORING_WASTE_PCT`, `CEILING_WASTE_PCT`, and `CONCRETE_WASTE_PCT` settings (with controls in Manage Materials), flooring by `floor_type`, ceiling drywall sheets, and ready-mix slab concrete lines in `get_supplier_quote_items`, room-area summary rows in CSV/TXT supplier quote exports, and tests in `tests/test_room_holes.py` (2026-11-23)
- [x] Room hole UI controls: "Opening clearance (in)" spinner in the stair properties panel and a project-level "Cut lower-level ceiling under stairs" switch in Settings (saved in the project file) (2026-11-23)
- [x] Room tool snapping & hover guides (SH3D parity Phase 1): rooms now snap to wall edges/faces/centerlines/endpoints like walls (shared `_compute_room_snap`; previously the snap result was discarded), snap indicators show while hovering in wall and room modes before the first click, and double-click inside a closed wall loop creates a room on the inside wall faces (`_get_wall_set_inner_polygon`). Tests in `tests/test_room_inner_polygon.py` (2026-11-23)
- [x] PDF printing / export with live preview (File > Print / Export PDF..., Ctrl+P / Ctrl+E, toolbar Export button). `Printing/` package: `print_settings.py` (paper sizes Letter/Legal/Tabloid/A4-A0/ANSI B-E/Arch C-E, orientation, margins, architectural + metric scales or fit-to-page, saved in the project file as `<PrintSettings>`), `print_renderer.py` (layout, level/layer filtering, editable title block, multi-page cairo PDF output) and `print_dialog.py` (preview with drag-to-reposition, level/layer selection, title block editor). Print all levels = one page per level, or pick levels/layers. `on_draw` refactored so `draw_scene(printing=True)` renders only committed content (no grid, selection, snap guides or previews). Tests in `tests/test_printing.py`. Real-printer support can reuse `render_page` via `Gtk.PrintOperation`.
- [x] Object grouping & unit manipulation (`ObjectGroup`, `CanvasGroupMixin`, `Ctrl+G` / `Ctrl+Shift+G`, canvas dashed bounding box + interactive rotation handle, unit move/rotate/lock/hide/delete/move-layer-or-level, right-click context menu, undo/redo, and XML project persistence) (2026-11-18)
- [x] All Objects explorer & enhanced object management in the Layers & Objects sidebar (unified searchable/filterable list of all objects & groups across all layers/levels, per-object selection sync, hide, lock, delete, custom names, multi-line comments with `💬` indicator, move between layers/levels, and XML persistence for `custom_name`, `comment`, `visible`, `locked`) (2026-11-18)
- [x] It is really hard to draw precise length walls. We need to make walls draw in increments of 0.25" or something like that. Also we need some method to prompt or maybe even automatically fix a wall that is drawn (at 39' 11.95" for example) to the nearest foot if it is really close. (2026-11-07)
- [x] Only layers assigned to the selected level should be shown / selectable. All other levels should be hidden / unselected / unselectable except when the layer is assigned to Global all layers. (2026-11-07)
- [x] Unable to copy and paste multiple windows at once... This should be possible not only with windows, but also with any type of object. (2026-11-07)
- [x] Unable to set custom heights for walls, either with rectangular walls or with sloped walls. (2026-11-07)
- [x] Instead of being hardcoded in, default window and door sizes should have a setting so that a user can set it easily. (2026-11-07)
- [x] Not all tools have use hints in the bottom bar. Add them for tools that don't have them. (2026-11-07)
- [x] Verified that all object types have a unique ID, and if not, then added unique IDs to all object types. We already have a function to do this. Also made sure that all object types use the same ID format. The format generated by the function should be the same as that used by Sweet Home 3d. (2026-11-05)
- [x] Phase 4 room holes: stair-derived floor openings (`Room.holes`, regenerated from the stair so they follow moves/edits/deletes), even-odd rendering, hole deduction from floor/flooring/ceiling/slab takeoff via new `extract_room_areas`, optional lower-ceiling cut setting, persistence by source link, and tests/test_room_holes.py (2026-11-04)
- [x] Dimension chain tool: live measurement preview while placing points, double-click a segment (select tool) to type an exact length (later points slide along the baseline), dragging chain points now snaps to features (intermediate points are constrained to the baseline), and a 70+ case test suite in tests/test_dimension_chain_tool.py (2026-11-04)
- [x] Fixed dimension chains: feature-snapped clicks (endpoint, midpoint, wall centerline/edge, face flush) now add points to the current chain (generic grid/angle/axis snaps and unsnapped clicks off the baseline set the offset), and double-click on a wall or room edge creates a chain for it (2026-11-04)
- [x] Continuous Dimension Chains partially implemented (Continuous aligned dimension strings with summary dimension) & Leader Callout Arrows (2026-11-01)
- [x] Blueprint tracing, calibration wizard & straightening transform (SH3D parity Phase 2): File > Import Blueprint… adds a PNG/JPG underlay, two-click calibration with real-distance entry (ft/in, mm, cm, m), interactive 3D perspective homography and paper curvature / edge-bow straightening tool with corner & edge handles, per-blueprint visibility/lock/opacity/rotation/move/remove controls in the Layers panel, undo/redo, and images embedded in saved projects (2026-10-31)
- [x] Edge-to-Edge Wall Snapping (SH3D parity Phase 1): face-flush/abutting snaps for walls of different thickness with cyan/orange guides, snapping now considers committed walls, and mixed-thickness corner joins are filled (2026-10-13)
- [x] SweetHome3D 2D feature parity gap analysis and ranked roadmap (deliverable: [docs/sh3d_2d_parity.md](file:///home/andrew/Documents/Python_Projects/EstiSketch/docs/sh3d_2d_parity.md) and updated TODO.md) (2026-10-10)
- [x] Added 2D & 3D stair railings to all stair types (straight, L-shaped, U-shaped switchback, winders, spiral) with left/right toggles, rail height, 2D plan rendering, and material takeoff & supplier quote itemization (2026-10-10)
- [x] Roof and overhang tools work with angled walls (sloped-top walls with height != height_at_end): eave planes calculate exact along-eave slope gradient g = (z_end - z_start)/length and sloping ridges (2026-10-10)
- [x] Roof and overhang tools work with walls on different levels: each eave starts at wall top elevation (level.elevation + wall.height), and asymmetric ridges shift automatically to plane intersection (2026-10-10)
- [x] Roof and overhang tools work with 0 wall thickness and correctly measure overhang from exterior wall face (centerline + wall.width/2), while strictly degrading to centerline math for 0-thickness walls (2026-10-10)
- [x] Reorganized roof engine into src/EstiSketch/ (models/roof.py, geometry/roof_solver.py, ui/properties_panel.py) with backwards-compatibility shims at root src/ (2026-10-10)
- [x] Added SweetHome3D-style upright labels via a shared `upright_angle` helper: wall, live-drawing, radius, arc, door and window labels follow the wall angle and flip when upside down (vertical text reads bottom-to-top) (2026-10-10)
- [x] Added door and window placement ghosts: a 40% opacity preview of the real symbol follows the cursor along walls, using the same hit-test as the click (shared `_locate_on_wall`), clamped inside the wall and hidden on locked layers (2026-10-10)
- [x] Added winder stairs for L-shaped stairs: "Winders" control in the stair properties dock (0 = flat landing, 2-5 = pie-shaped treads) with step numbering, hit-testing, and persistence of winder/turn/landing fields in project files (2026-10-10)
- [x] Fixed importing from SH3D: connected walls are now properly grouped into wall sets with snapped joints and loop closures, enabling Cairo miter joins across all connected walls and loop corners, and added support for curved walls via `arcExtent` (2026-10-10)
- [x] Fixed auto-generated rooms for curved walls: rooms created from closed loops containing curved walls now sample points along the arc, allowing rooms to follow wall curvature accurately, correctly detecting clicks in curved wall bulges, and supporting 2-wall curved room loops (2026-10-10)
- [x] Streamlined pitch spinners in Roof Properties Dock (consolidated redundant spinners into a single pitch control with dual-pitch mode and clean read-only slope takeoff rows), updated live 3D surface area and canvas annotations immediately on pitch adjustment, and ensured triangular and equal-sided polygons with hip roofs generate 0 ridge lines with all hips meeting at a single apex. (2026-10-05)
- [x] Refactored and implemented unified 3D roof geometry engine supporting both auto-generated and manually edited roofs via functional mathematical pipeline, variable eave overhang offsetting, analytical asymmetric pitch solving, algebraic 3-plane junction solving, and Phase 4 headless invariant test suite. (2026-10-05)
- [x] Complex roof auto-generation for L-shaped, T-shaped, and multisided homes: auto-generates dual/intersecting ridges, valleys from ridge intersection to inside corners/overhang, hips from ridge intersection through outside corner to overhang, rakes/eaves at wing ends (supporting both gable and hip treatments), straight skeleton solver for multisided convex roofs, smart wall marking inference, and dynamic recalculation on overhang adjustment. (2026-10-03)
- [x] building_takeoff.py lines 694 and 695 should not have a hardcoded fallback value. Warned user via UserWarning and returned empty results when geometry is missing instead of hardcoded fallbacks. (2026-09-29)
- [x] After marking walls and then auto generating a gable roof, ridge line does not extend or retract to follow overhang when overhang size is edited. (2026-09-29)
- [x] Edited ridgelines are not persistent after auto generating a roof. Added click-and-drag ridge recalculation of side pitches, and property dock controls to adjust individual pitches which reposition the ridge. (2026-09-29)
- [x] Does not seem to be any way to set different pitches for different parts of the roof anywhere in the GUI, and I don't see a way to manually edit pitches at all. (2026-09-29)
- [x] Fixed GUI pitch editing: added Pitch Mode selector (Uniform vs Asymmetric Dual Pitch), per-side pitch spin buttons, and interactive individual slope facet list in Roof Properties Dock (2026-09-29)
- [x] Fixed ridgeline drag persistence and bi-directional pitch recalculation: dragging ridge lines persists coordinates and updates side pitches; adjusting side pitches moves the ridge line (2026-09-29)
- [x] Fixed gable ridge line overhang tracking: ridge lines now dynamically extend or retract when overhang distance is edited (2026-09-29)
- [x] Removed hardcoded 24.0/30.0 fallback in building_takeoff.py, added wall edge fallbacks, and warned user via UserWarning when roof points are missing (2026-09-29)
- [x] Roof components (ridges, valleys, hips, rakes, eaves, tie-ins, and multi-plane facets) (2026-09-29)
- [x] Roof design - Complex roof shapes (manual line sketch, topology cleaning, multi-plane 3D takeoff) (2026-09-29)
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
- [x] Implemented roof design - Complex roof shapes, manual line sketching (Shift+L), topology cleaning, and multi-plane 3D takeoff (2026-02-01)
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


_Last updated: 2026-11-27_
