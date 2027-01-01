# EstiSketch Release Notes

## Version 1.3.0
**Date:** 2026-12-31

### What's New
- **Shed & Outbuilding Design Tools:** Design sheds and outbuildings easily with timber skid foundations, handmade single and double barn swing doors, T-111 vertical grooved siding (no separate sheathing needed beneath it), bare-stud interior walls, and a **None** option for wall insulation.
- **Themes, Dark Mode & Visual Polish:** Choose between Light, Dark, and System interface themes, pick Light, Dark, Warm Vellum, or Blueprint 2D canvas styles, color objects by layer, customize line weights, and enjoy crisp icons that automatically adapt to your theme.
- **Smarter Drafting, Snapping & Precision:** Draft faster with Smart Guides and polar alignment tracking, unit-aware Snap to Grid, a Favorites palette for quick access to your go-to tools and items, inline length typing while you draw, and alignment rules that keep objects positioned where you expect them.
- **3D Presentation, Section Cuts & Saved Views:** Slice through models with interactive 3D section cuts, save and jump between built-in camera views, inspect realistic ceilings, export models as Wavefront `.obj` files, and enjoy improved photorealistic rendering and architectural view options.
- **Architectural Trim, Moldings & Wall Tile:** Add baseboards, crown molding, trim profiles, and wall tile or wainscoting layouts directly to your walls and rooms.
- **Upgraded Annotations & Dimensions:** Add radial and diameter dimensions, use associative dimensions that update automatically whenever walls or shapes move, and apply reusable text styles across your plan.
- **3D Asset Import Wizard & Asset Packs:** Bring in custom `.glb`, `.gltf`, and `.obj` models with a step-by-step import wizard and manage downloadable `.esk-pack` asset packs in one place.
- **Customizable Workspace & Guided Tour:** Personalize which side the dock sits on, adjust toolbar density, pin favorite shortcuts, choose default flyout tools, and walk through an interactive step-by-step tour for new users.
- **Custom Dimension Inputs:** Selecting **Custom** for door, window, wall, footer, or stud spacing sizes now lets you type an exact measurement directly.

### Bug Fixes & Improvements
- **Complete Metric Unit Support:** Fixed remaining property panels, foundation and footer offsets, baseboards, circle and arc inspectors, floor patterns, and dialogs that still showed inches when working in Metric mode.
- **Snapping & Preview Consistency:** Fixed snapping when starting dimension lines, placing or moving stairs, and drawing polylines, rooms, and dimension chains.
- **Dark Mode Readability:** Improved contrast for 2D dimension lines, labels, the compass rose, and the floating top action bar on dark desktop themes.
- **Roof, Stair & Selection Fixes:** Lined up gable walls flush with the walls below on polygon and porch roofs, fixed U-shaped stair ceiling cutouts and guardrails, fixed roof edge selection, and fixed box-selecting radial and diameter dimensions.
- **Stability, Performance & Security:** Sped up 3D asset reloading, made the Settings dialog reopen reliably after closing, improved focus handling when dialogs stack, and strengthened safety checks for imported files and add-ons.

---

## Version 1.2.2
**Date:** 2026-12-27

### New Features & Improvements
- **Polygon Roof Drawing & Direct Editing:** Added polygon roof drawing and direct vertex/edge editing (`geometry/roof_polygon.py`), integrated with the 3D roof solver, `PropertiesDock`, and Contextual Action Bar.
- **Custom Tile Shower Fixture:** Added a configurable custom tile shower fixture with tiled walls, curbs, and recessed niches.
- **2D Canvas Viewport Persistence:** Saved and restored 2D canvas zoom/pan viewport state across project sessions.

### Bug Fixes
- **Baseboard Rendering:** Updated baseboard rendering to respect floor-level door cuts and ignore windows.
- **Wall Geometry, UI State & Single-Instance Fixes:** Resolved known bugs across wall separation, zoom-scaled wall hit targets, `Esc` wall-chain cleanup, 3D centered walls and bottom-view floor closure, sticky cabinet tool mode, remembered dialog tabs, and single-instance sub-windows.

### Packaging & Website
- Added combined Universal macOS `.pkg` packaging (`packaging/build_macos_universal_pkg.py`) wrapping both Apple Silicon (`arm64`) and Intel (`x86_64`) native payloads, built and verified in CI in addition to the separate per-architecture `.pkg` installers.
- Marked macOS `.pkg` installers as experimental on the website and added step-by-step unsigned Gatekeeper installation instructions (**System Settings → Privacy & Security → Open Anyway**).
- Clarified across `site/index.html` and `site/pro/index.html` that EstiSketch Pro is an add-on only and requires installing EstiSketch Free first.
- Bumped release version to `1.2.2` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, `site/pro/index.html`, `site/pro/latest.json`, and tests.

---

## Version 1.2.1
**Date:** 2026-12-24

### Bug Fixes & Improvements
- **Add-on Host Version Compatibility & Upgrade Prompts:** Added `min_estisketch_version` support in `addon_manifest.json`, `pyproject.toml` (`[tool.estisketch]`), and `PluginMetadata`. `PluginManager` now gates add-ons requiring a newer EstiSketch host before importing them without logging load errors, and the Add-on Manager / startup flow displays a calm **`[Update Required]`** status badge, inline **`Update EstiSketch`** action, and friendly upgrade dialog instead of red error messages.

### Packaging & Infrastructure
- Bumped release version to `1.2.1` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, `site/pro/index.html`, `site/pro/latest.json`, and tests.

---

## Version 1.2.0
**Date:** 2026-12-23

### Highlights
- **3D Rendering Tiers — OpenGL 3.3, Native Preview Ray Tracing & Blender Cycles:** Keeps the hardware-accelerated **OpenGL 3.3** viewport (`estisketch_3d_gl`) as the default for live drafting and walkthroughs; adds the opt-in, zero-dependency **`estisketch_3d_rt`** CPU path tracer (no external C++ denoiser libraries required) with shared binned-SAH BVH, Preetham physical sun/sky (with sun angle overrides and sky turbidity controls), GI light portals, Cook-Torrance GGX and procedural material evaluation, albedo/normal AOVs, ACES Filmic/AgX/Reinhard tone mapping, worker-thread scene building, configurable thread allocation, and a progressive GTK4 **`PhotoRenderDialog`** (`File -> Export -> Render Image (Ray Trace)...` and 3D HUD); preserves **Blender Live Sync** / `.glb` export for offline Cycles studio rendering; and exposes plugin render/lighting/camera-bookmark hooks powering **EstiSketch Pro Render Studio** (background queue, 2K/4K, 512 spp, pure-Rust AOV denoising, saved views batch render, and Client Proposal Sheets).
- **UX & Discoverability Overhaul:** Added a global `Ctrl+K` Command Palette (`Tools -> Command Palette...`), a floating 2D Contextual Action Bar, a streamlined `PropertiesDock` (inline Name/Layer/Notes identity bar, contextual quick actions, smart Building Units visibility, and plugin overview card slot), intent-based header menus (`File · Tools · ☰`) with clarified 5-group toolbar flyouts, a quick status-bar measurement unit switcher, and a live status task pill.
- **Video Walkthroughs & Documentation:** Wired the published 5-episode *EstiSketch Core Tutorial Series* YouTube playlist (`VIDEO_TUTORIALS_URL`) and `@estisketch` channel into `Help Menu`, `Ctrl+K`, `Welcome Panel`, `Help Center -> Starter Tutorials`, and `estisketch.com`, and refreshed `help_content.py` and `README.md` for all v1.2.0 workflows.
- **3D Rendering, Lighting & Framing Upgrades:** Added artificial interior 3D point lighting with emissive fixture diffusers, upper-story ceiling soffits, 3D framing member and post footing visualization with live 3D HUD controls, PBR normal/roughness texture maps, anisotropic filtering, geometric-normal SSAO/crease ink, Metal Siding and Grass PBR presets (29 built-in materials), slope-aligned roof UVs, embedded textures in `.glb` export, and automatic beam/column roof-fitting and post trimming.
- **Local Model Context Protocol (MCP) Server:** Added a zero-dependency local-only MCP endpoint (`estisketch --mcp` / `python -m EstiSketch.mcp` stdio plus opt-in localhost Streamable HTTP), configuration dialog (`Tools -> Local MCP Server...`), and plugin MCP provider hooks.
- **Drafting & Geometry Improvements:** Added smart door/window label collision avoidance, mitered baseboard polylines, wall corner snapping, sloped-bottom gable infills, shed roof blocking-edge and tie-in wall extensions, cabinet material override/part refinements, and refreshed demo house plans.

### Bug Fixes & Stability
- Added a crash handling and diagnostic reporting system along with native 3D binary compatibility checks and outdated-binary warnings.
- Fixed the AppImage `xkbcommon` startup crash by bundling `xkeyboard-config` and exporting `XKB_CONFIG_ROOT` in `AppRun`.
- Added AppImage `.zsync` update metadata (`gh-releases-zsync`) and dynamic `X-AppImage-*` desktop metadata.
- Fixed flat/dropped ceiling facet clipping, wall segment mesh deduplication, and 3D viewport framing provider startup initialization.

### Packaging & Infrastructure
- Bumped release version to `1.2.0` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.
- Added `estisketch_3d_rt` workspace, zero-OIDN/no-external-denoiser checks, `libOpenImageDenoise` AppImage exclusion, and headless ray-tracing smoke verification across `packaging/qa_packaging.py` and `tests/test_packaging_qa.py`.

---

## Version 1.1.2
**Date:** 2026-12-18

### Packaging & Infrastructure
- Bundled `openpyxl` across Windows (`.exe`) and macOS (`.pkg`) Conda/Constructor/Pixi installers (`construct.yaml`, `conda-recipe/meta.yaml`, `pixi.toml`), Linux AppImage (`packaging/estisketch.spec` including `et_xmlfile`), Debian `.deb` recommends (`packaging/build_deb.py`), Flatpak (`packaging/build_flatpak.py`, `packaging/flatpak/io.github.andyswings.EstiSketch.yml`), Snap (`snap/snapcraft.yaml`), and CI release builds so EstiSketch Pro Excel (`.xlsx`) exports work out of the box.
- Bumped release version to `1.1.2` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.

---

## Version 1.1.1
**Date:** 2026-12-17

### Bug Fixes — Metric & Imperial Unit Consistency
This bug-fix release addresses remaining hardcoded imperial formatters and UI labels that persisted after our earlier unit-system work:

- **Unit-Aware Settings Dialog (`Snapping & Precision` and `Drawing Defaults`):** Length settings now display and edit in the selected unit (`mm`, `cm`, `m`, or `inches`), update live when changing **Measurement units**, and preserve exact internal inch values on untouched controls without rounding drift.
- **Near-Meter Wall Length Snapping:** Near-foot snapping, selection context-menu actions (`Snap Length to Nearest Meter`), confirmation dialogs, and Settings options/tooltips now snap to and reference whole meters (`1 m`) when a metric unit system is active.
- **Room Tags, Door/Window Labels & Project Summary:** Fixed on-canvas door and window labels, room tags (`m²` / `m`), plain-text summary and multi-unit takeoff reports, and the live Project Summary panel/dialog (refreshing automatically on `config-changed`).
- **Roof Pitches, Roof/Ceiling Properties & 3D HUD:** Roof pitch annotations (`2D` canvas, roof plane names, and `3D` drag-pitch HUD) now display in degrees (`°`) in metric mode; `RoofPropertiesWidget`, `RoofLinePropertiesWidget`, and `RoomPropertiesWidget` (vaulted pitch, ceiling drop, tray border, flat peak width, eave height, overhang, slope list, and 3D area readouts) switch between imperial and metric units cleanly.
- **Callouts, Readouts & Standalone Dialogs:** Updated beam/railing/wall-cleanup callouts, `LayersPanel` and `Select Object` menu labels, `FixtureBrowser` dimensions, `Beam`/`Column`/`Railing`/`Stair` property readouts, `BuildingUnitsDialog` mirror coordinates, `LengthInputDialog` examples, `WallCleanupDialog` tolerances, and basic print page margins. (Remaining editable non-roof inspector spinbuttons and imperial preset dropdowns are tracked separately for a follow-up pass.)
- **Building Units Disambiguation:** Renamed the Properties dock `"Units..."` button and `"Unit:"` dropdown label to `"Building Units..."` and `"Building unit:"` with a tooltip clarifying that measurement units are configured in Settings.

### Packaging & Infrastructure
- Bumped release version to `1.1.1` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.

---

## Version 1.1.0
**Date:** 2026-12-16

### Highlights
- **3D Asset Library v2 & Realistic PBR Shading (147 Assets):** Expanded the built-in catalog with 87 sculpted Blender `.glb` models and new Tier 1 parametric builders, Cook-Torrance GGX PBR shading with environment reflection, 8 new procedural material styles (`WoodFine`, `FabricWoven`, `Leather`, `Marble`, `Granite`, `BrushedMetal`, `Porcelain`, `Foliage`), 28 built-in presets, `128×128` 3D thumbnails, auto-projected 2D plan symbols, Grid/List + 3D/2D browser previews, Favorites, and Recents.
- **Editable OBJ/GLB Fixtures & External PBR Material Import:** Import multi-material `.obj`/`.mtl` and `.glb`/`.gltf` models as editable fixtures (`File -> Import -> 3D Fixture / Model`) or load external image textures, PBR folders, and `.mtl` libraries (`File -> Import -> PBR Material / Texture`), with per-part PBR editing in the Properties Dock, 3D Paint Brush per-slot material painting, and `.esk` embedding.
- **Wall Cleanup, Auto-Heal & 3-Way T-Junctions:** Added `Tools -> Clean Up & Heal Walls...` to remove degenerate stubs, heal corner/T-junction gaps, and merge collinear wall chains, paired with upgraded 2D/3D T-junction and mixed-thickness miter joins.
- **HVAC Registers, Diffusers & Controls:** Added 7 end-to-end HVAC symbols (`hvac_supply_*`, `hvac_return_*`, `thermostat_wall`, `mini_split_indoor`) across 2D drafting, 3D meshing, Blender sync, and `.sh3d` import.
- **Update Notifications & Seamless In-Place Upgrades:** Added non-blocking new-release notifications (`Help -> Check for Updates...`) with download links, in-place replacement support for Windows (`.exe`) and macOS (`.pkg`) installers, and automatic same-major Pro license carry-over (while isolating cross-major boundaries).
- **8 Showcase Example Plans & Example Projects Gallery:** Expanded `examples/demo_houses/` with curved sunroom, cathedral chalet, modern flat-roof loft, open-to-below foyer, and 3-story spiral tower showcase projects, fixed AppImage/frozen example discovery, and added `File -> Example Projects Gallery...`.

### Bug Fixes
- Fixed `find_examples_root()` so frozen/AppImage builds always prioritize valid bundled `_internal/examples` and `$APPDIR/usr/share/estisketch/examples` paths (skipping empty directories), and updated Help Center tutorial sample links.
- Auto-fallback to `GSK_RENDERER=cairo` in Linux VMs (VirtualBox/VMware) to prevent blank GTK windows on startup.
- Bundled a dereferenced AppImage `$APPDIR/etc/fonts` fallback configuration to eliminate Fontconfig startup errors.
- Fixed duplicate struct field initializations in Rust `mesher` tests.

### Packaging & Infrastructure
- Bumped release version to `1.1.0` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.
- Added `packaging/patch_constructor_upgrade.py` and fixed `uninstall_name: EstiSketch` so Windows `.exe` and macOS `.pkg` installers cleanly replace older installed versions in-place.

---

## Version 1.0.3
**Date:** 2026-12-13

### Highlights
- **Native macOS Installers (`arm64` & `x86_64`):** Added native macOS `.pkg` installers built with Conda, Constructor, and Menuinst (installing an `EstiSketch.app` launcher bundle) for both Apple Silicon (`arm64`) and Intel (`x86_64`) Macs.
- **macOS Runtime & Native 3D Support:** Configured PyO3 macOS dynamic symbol linking (`pyo3-build-config`), Conda GTK4 GI typelib/schema/data paths (`_configure_macos_gtk_runtime()`), `~/Library/Application Support/EstiSketch` config storage, and native `Gtk.FileDialog` file dialogs.
- **Automated macOS CI & Download Support:** Added a `build-macos` GitHub Actions release matrix (`macos-15` and `macos-15-intel`), extended `packaging/qa_packaging.py` with `.pkg` verification, and added macOS `.pkg` downloads to `estisketch.com`.

### Packaging & Infrastructure
- Bumped release version to `1.0.3` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.
- Added `packaging/make_icns.py`, `conda-recipe/build.sh`, and `packaging/build_macos_installer.sh` to bundle GTK4, the native Rust 3D viewport, and `examples/demo_houses` on macOS.

---

## Version 1.0.2
**Date:** 2026-12-13

### Highlights
- **Windows GTK4 Pro Activation & Add-on Manager Lockup Fix:** Made the Add-on Manager non-modal, deferred live add-on reload out of native `Gtk.FileDialog` finish callbacks, and hardened modal window teardown so activating EstiSketch Pro on Windows never leaves the main window unresponsive.
- **Single-Instance Add-on Manager & Clean Focus Restoration:** Prevented duplicate Add-on Manager windows, suppressed stale Welcome Panel re-spawning while Add-on Manager is open, and cleanly released `transient_for` before restoring parent window focus.

### Bug Fixes
- Made `AddonManagerDialog` non-modal (`set_modal(False)`), deferred folder/archive installs via `GLib.idle_add`, and cleared transient parenting cleanly on `close-request`.
- Hardened `WelcomePanel` and its Release Notes modal teardown (`set_modal(False)`, `set_transient_for(None)`, deferred parent focus restoration) so closing startup dialogs never stalls Win32 input.

### Packaging & Infrastructure
- Bumped release version to `1.0.2` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.
- Bundled `cryptography` in the Windows Conda/Constructor installer (`conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`) for backwards compatibility with legacy pure-Python Pro add-ons.

---

## Version 1.0.1
**Date:** 2026-12-13

### Highlights
- **Shed / Porch Roof Tie-In & Cooktop Height Fixes:** Extended single-pitch shed and porch roofs upslope along their pitch plane to tie cleanly into steeper adjacent main roofs, and aligned `range_stove` cooktops with kitchen base cabinets at `36.0"`.
- **Bundled Demo House Samples Across All Installers:** Packaged `examples/demo_houses` across Linux `.deb`, AppImage, Flatpak, Snap, and Windows `.exe` installers and refreshed bundled sample projects to `.esk` format.
- **Website & Automated Release Pipelines:** Launched `estisketch.com` (`site/`) with dynamic latest GitHub Release download resolution, wired `estisketch.com` links into the app UI, and automated Snap and Flatpak release packaging.

### Bug Fixes
- Extended shed/porch roof upslope tie-in edges along the exact roof plane until intersecting steeper adjacent roof facets (supporting dual porches, notched tie-ins, and valley kinks).
- Scaled `.glb` fixture meshes against `native_size_m` and calibrated countertop mount elevations so `range_stove` cooktops sit flush at `36.0"`.

### Packaging & Infrastructure
- Bumped release version to `1.0.1` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, `site/index.html`, and tests.
- Added `build-snap` and `elfutils` support to `.github/workflows/release.yml` and bundled `examples/demo_houses` in all five platform installers.

---

## Version 1.0.0
**Date:** 2026-12-08

### Highlights
- **EstiSketch v1.0.0 Public Release:** Graduates from beta with full 2D architectural drafting, real-time native Rust/OpenGL 3.3 3D viewport, Blender live sync, material takeoffs, and fit-to-page PDF printing.
- **Non-Modal 3D Viewport HUD Panels:** Replaced modal `GtkPopover` menu dropdowns in the 3D HUD bar (`Brush`, `Camera`, `Floors`, `Display`, `Export`) with non-modal overlay panels so outside clicks and `Escape` dismiss cleanly without input lockups.
- **Add-on Licensing Hook & Version/Credits Polish:** Added `EstiSketch.is_pro_licensed()` stub helper and synchronized `v1.0.0` version and author/copyright credits across the About dialog, Help Center, status bar, Welcome Panel, and installers.
- **Cross-Platform Packaging:** Updated Debian (`.deb`), Linux `AppImage`, `Flatpak`, `Snap`, and Windows Conda (`constructor`) manifests to `1.0.0`.

### New Features
- Added `EstiSketch.licensing.is_pro_licensed()` (re-exported on `EstiSketch`) as the central entitlement helper stub ahead of HTTPS key verification.
- Added unified `APP_AUTHORS` and `APP_COPYRIGHT` metadata in `EstiSketch.version` wired into `Gtk.AboutDialog`.

### Bug Fixes
- Fixed 3D viewport HUD menu buttons/dropdowns remaining highlighted and freezing input until `Escape` when clicking outside on GTK4/Wayland.

### Packaging & Infrastructure
- Bumped release version to `1.0.0` across `src/EstiSketch/version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `snap/snapcraft.yaml`, Flatpak AppStream metainfo, `README.md`, and tests.

---

## Version 0.7.0-beta
**Date:** 2026-12-06

### Highlights
- **Startup Splash Screen & Responsive Welcome Panel:** Launch straight into an unobstructed widescreen Welcome Panel (`1280×543`) with quick actions (New Blank Plan, Open Existing Plan, Blueprint & `.sh3d` import, recent plans, starter templates, What's New highlights, Release Notes, Help Center, and startup toggle), reopenable anytime via **☰ → Help → Welcome Panel**.
- **Open-Core Plugin Host API & Live Add-on Manager:** Added the `estisketch.plugins` host contract (`PluginManager`, live hot-reloadable Add-on Manager, `File · Tools · ☰` header menu layout, and dynamic add-on branding with clean Free fallback), decoupled Pro Estimator/Printing/Floor Plan Generator into `estisketch-pro`, and added built-in fit-to-page PDF printing in Free.
- **Unified 2D Toolbar & Compact 3D HUD:** Replaced 2D workbench mode switching with a unified grouped toolbar + 4 flyout menus, and organized the 3D viewport HUD bar into compact `Camera ▾`, `Floors ▾`, `Display ▾`, and `Export ▾` popovers.
- **Blender Material Fidelity, Wall Hover Measures & Native Lighting Symbols:** Added sRGB-linear glTF export with procedural Blender shaders, pre-click wall clear-space measurements, 5 native ceiling/wall lighting & exhaust fan fixtures, gable/rim-band wall finish inheritance, and automatic `.xml` → `.esk` project upgrade on save.

### New Features
- **Startup Splash Screen & Welcome Panel:**
  - Undecorated splash screen with live startup progress (`SHOW_SPLASH_SCREEN`) and plugin-overridable branding.
  - Responsive, vertically scrollable Welcome Panel (`SHOW_WELCOME_PANEL`) adapting cleanly from large desktop monitors down to small laptop screens, with dedicated Free and Pro widescreen banners and live add-on branding synchronization.
- **Add-on / Plugin Manager & Open-Core Architecture:**
  - Install, enable, disable, or uninstall add-ons from local folders, `.zip`, `.whl`, `.tar.gz`, `.py`, or catalog URLs with zero restart required.
  - Added Free fit-to-page PyCairo/GTK4 `basic_print` PDF/print support (`File → Print / Export PDF...`) when no Pro print handler is active.
- **Drafting, 3D & Interop Enhancements:**
  - Pre-click wall hover clear-space readouts (`compute_wall_hover_measurements`), whole-group scaling handles & `GroupPropertiesWidget` immutability guards, and 5 native lighting/ventilation symbols (`recessed_light`, `recessed_light_wet`, `ceiling_light`, `wall_sconce`, `exhaust_fan`).
  - Automatic conversion of legacy `.xml` files to portable `.esk` bundles on Save, plus host wall finish & color propagation to gable triangle infills and rim bands.
  - `estisketch-demo-studio` standalone plugin extraction with `--demo-replay` hooks.

### Bug Fixes
- **3D Snapshot, Cutouts & Rendering:** Fixed blank 3D snapshots after live `Gtk.GLArea` realization (`render_offscreen` EGL/GPU state preservation), fixed opaque windows/doors across overlapping parallel walls, eliminated stray Cairo line between room tags and cursor (`cr.new_path()`), and fixed rotated fixtures resetting to 0° in Blender standalone/live sync.
- **UI & Placement Stability:** Fixed premature corner snapping on cabinets (`8"` tolerance), multi-level & stale-layer Object Browser placement misfires, Objects list scroll jumping on checkbox toggle, and hamburger **Exit** failing to close the main window.
- **Security:** Upgraded `pyo3` to `0.29.3` (resolving `RUSTSEC-2026-0177` and `RUSTSEC-2026-0176`).

### Packaging & Infrastructure
- Bumped release version to `0.7.0-beta` (`0.7.0b0` / `0.7.0~beta`) across `version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `README.md`, and `tests/test_basic.py`.
- Bundled `RELEASE_NOTES.md` and `welcome_banner.jpeg` into Linux `.deb`, `AppImage`, and Windows Conda installers so in-app Release Notes work out of the box.

---

## Version 0.6.0-beta
**Date:** 2026-12-02

### Highlights
- **Single-Pitch Shed & Porch Roofs:** Generate single-pitch shed roofs directly off a drawn porch floor (with zero gable walls required) or from marked walls, complete with automatic house-wall tie-in detection, editable eave height, slope rotation/flip controls, 2D slope arrows, open porch ceilings (`None`), and live 3D rendering.
- **2D/3D Drafting, Zoom & Rendering Polish:** Fixed two-finger touchpad zoom and pinch-to-zoom across both 2D and 3D views, fixed unmitered 2D wall corners across all loop/set/thickness cases, rendered all 15 2D & 3D floor texture patterns accurately, and fixed double bi-fold doors, room handle picking, `KitchenLayoutDialog` live preview, click-then-drag smoothing, `Ctrl+S` in 3D view, and an SH3D-style right-click `Select Object ▸` menu.
- **Stage 1 Pre-Launch Polish:** Added dynamic window titles showing active project & dirty state (`*`), a new **About EstiSketch** dialog (`File > Help` / Help Center), status-bar version readout, updated application descriptions, and ground-floor-only footer restrictions.

### New Features
- **Shed Roof Drawing & Open Porch Floors:**
  - Right-click any floor/room (or click **Generate Shed Roof** in Floor Properties) to generate a single-pitch roof anchored to the porch perimeter—no gable walls needed.
  - Automatically detects abutting building walls for 0" tie-in overhangs, points the initial slope away from the house wall, sets open porches to **`None (Open / Porch)`** ceiling mode (avoiding flat ceilings hovering under porch roofs), and keeps the roof synced when porch corners or floors move.
  - Added `Eave Height`, `Rotate Slope`, and `Flip Slope` controls in Roof Properties and right-click menus, plus downslope directional arrows in 2D and support for wall-bound `shed` loops (`1 eave + 2+ tie-in/gable`).
- **Right-Click `Select Object ▸` Submenu:** Stacked/overlapping objects at the cursor can now be chosen directly from the right-click context menu (unified with Tab-to-cycle hit testing).
- **Immediate `KitchenLayoutDialog` Live Preview:** Switching presets, sizes, or options now updates an in-dialog scaled top-down `Layout Preview` and synchronizes the live canvas ghost immediately without clicking "Place Layout" first.
- **Project Title & Version UI:** Main window title shows `{Project Name} — EstiSketch v{version}` with dirty indicator (`*`), paired with a new GTK4 **About EstiSketch** dialog, status-bar version badge, and Help Center `About...` link.
- **Stairwell Guardrail Enhancements:** Newly drawn stairs default `has_opening_railing=True`, adding an upper level auto-links unlinked lower-level stairs, `StairPropertiesWidget` exposes a railing height spinbutton with live cutout sync, and stairs/floor openings offer right-click guardrail toggles.

### Bug Fixes
- **Two-Finger Zoom & Pinch-to-Zoom (2D & 3D):** Enabled `Gtk.EventControllerScrollFlags.VERTICAL` on `CanvasArea` (replacing disabled `NONE`), removed legacy GTK3 `get_pointer()`, fixed cumulative `Gtk.GestureZoom` scaling via `begin`/`scale-changed`/`end`, clamped 2D zoom bounds cleanly without offset drift, normalized `Gdk.ScrollUnit.SURFACE` pixel deltas, and added `Gtk.GestureZoom` + surface scroll normalization to `Viewport3DWidget`.
- **2D Wall Corner Mitering:** Fixed unmitered corners caused by separate `wall_sets`, reversed wall directions, mid-loop width/opacity breaks before the closing corner, and sub-threshold endpoint drift (`collect_wall_corner_joins()` in `geometry/wall_joins.py`), and snapped near-closing typed lengths cleanly in `apply_wall_length()`.
- **All 15 Floor Patterns (2D & 3D):** Implemented GLSL shaders for herringbone, chevron, 1/2 & 1/3 offset tile, hexagon, basketweave, plush/Berber carpet, and wide LVP plank with distinct tile scales (`tile_12`/`tile_18`/`tile_24`), and improved 2D low-zoom stipple/joint clarity.
- **Double Bi-Fold Doors in 2D:** Normalized `"double_bi-fold"`/`"door_frame"` preset keys across `window_door_sizes.json`, `door_window_renderer.py`, and `properties_dock.py` so double bi-fold door leaves render accurately in 2D.
- **Room / Opening Handle Priority & Smooth Dragging:** Prioritized selected room and floor-opening vertex handles over surrounding walls, kept sibling handles visible while dragging a corner, eliminated accidental press-vs-drag misfires (`DRAG_THRESHOLD_PX` + press token deduplication), and skipped spurious undo snapshots on clicks without movement.
- **3D Keyboard Shortcuts & Ground-Floor Footers:** Propagated `Ctrl`/`Meta`/`Super` shortcuts (including `Ctrl+S` Save) out of `Viewport3DWidget._on_key_pressed()`, and restricted wall footers strictly to ground-floor levels across 2D, 3D `SceneIR`, Blender export, editing/paste, and auto-generated floor plans.

### Packaging & Infrastructure
- Bumped release version to `0.6.0-beta` (`0.6.0b0` / `0.6.0~beta`) across `version.py`, `conda-recipe/meta.yaml`, `construct.yaml`, `pixi.toml`, `README.md`, and `tests/test_basic.py`.
- Rebuilt native Rust 3D extension and built/smoke-verified Linux installers: `dist/estisketch_0.6.0~beta_amd64.deb` and `dist/EstiSketch-0.6.0-beta-x86_64.AppImage`.

---

## Version 0.5.0-beta
**Date:** 2026-12-01

### Highlights
- **Native Rust + OpenGL 3.3 Real-Time 3D Engine:** Replaced placeholder 3D views with an embedded GPU-accelerated Rust/OpenGL 3.3 viewport (`estisketch_3d_core`, `estisketch_3d_gl`, `estisketch_3d_py`) featuring interactive 3D picking/editing, MRT Screen-Space Ambient Occlusion (SSAO), directional shadows, `.glb` export, and verified Windows 11 OpenGL-on-D3D12 compatibility.
- **Portable `.esk` Archives, Blender Live Sync & Sweet Home 3D Interop:** Introduced the self-contained `.esk` ZIP project format, standalone `"Open 3D in Blender..."` with automatic `Ctrl+S` live delta sync back into EstiSketch, 3D model import (`.glb`/`.gltf`/`.obj`), and `.sh3d` export + upgraded importer.
- **Stage 1 Feature Completeness:** Added Searchable Help Center, Built-in Sample Projects, 5-Category Preferences & Auto-Save/Crash Recovery, Room Tags & Project Summary Panel, 2D/3D PNG/JPG Image Export, Architectural Layout Checks (`Ctrl+Shift+L`), Multi-Option Floor Plan Generator, and the In-App Bug Reporter.

### New Features
- **Embedded 3D Viewport & Interactive 3D Editing:**
  - Orbit and Walkthrough camera navigation, 6 standard camera presets, Dollhouse level slicing, Auto-Hide Roofs, and `Textured`, `Clay`, `Sketch`, and `X-Ray` visual modes.
  - Pure-Rust triangle BVH raycast picking (`ScenePicker`), bidirectional 2D↔3D selection sync, 3D Paint / Material Brush (plus `Shift+Click` room fill & `Alt+Click` eyedropper), constrained opening sliding along walls, floor-constrained/wall-clamped fixture moving & rotation, direct wall-height & roof-pitch dragging, parametric sink bowls with countertop cutouts, procedural doors/windows/cabinets, and headless EGL snapshot/`.glb` export.
- **One-Click Blender Live Sync:** Launch `"Open 3D in Blender..."` using EstiSketch's own 3D assets (no Home Builder 5 add-on required; optional HB5 mode still supported) with automatic `Ctrl+S` delta sync back into EstiSketch as a single undoable step.
- **Portable `.esk` Format & Custom 3D Assets:** Single-file `.esk` ZIP bundles (`project.xml`, `manifest.json`, `views.json`, 3D overrides, blueprints, and embedded `.glb` assets) alongside backwards-compatible `.xml` support, plus `File > Import 3D Asset` (`.glb`, `.gltf`, `.obj`) with automatic 2D convex-hull plan projections.
- **Sweet Home 3D (`.sh3d`) Export & Upgraded Importer:** Headless export (`File > Export Sweet Home 3D (.sh3d)...`) and expanded multi-level `.sh3d` import restoring walls, rooms, openings, keyword-matched fixtures, stairs with auto-holes, dimensions, texts, and blueprint underlays.
- **Complex Roofs, Conical Curved Roofs & Cathedral Ceilings:** Added U-shaped multi-wing roof solver, conical/radial roofs over curved walls (with tie-in extension to adjacent roofs), 3-eave + 1-gable half-hip roofs, cathedral pitched ceilings following overlying roof facets, and automatic stairwell/floor-opening guardrails.
- **Architectural Layout Checks & Multi-Style Floor Plan Generator:** Non-modal layout checker (`Ctrl+Shift+L`) auditing door ingress/egress, bathroom enclosure, stair clearances across levels, window obstructions, en-suite bath access, furniture-on-cutout collisions, and roof drainage; plus parametric 1–5 bedroom, 1–2 story, 6-style Floor Plan Generator with live 2D previews.
- **Documentation, Summary, Exports, Auto-Save & Printing:** Added searchable Help Center & Sample Projects menu, on-canvas/print Room Tags & Basic Summary Panel, 2D/3D PNG/JPG Image Export, 5-category Settings UI, periodic auto-save with rolling backups & startup crash recovery, In-App Bug Reporter (with viewport capture & zip bundle export), native `Gtk.PrintOperation` scaled/tiled PDF printing, pocket door cavity/framing calculation, wall ray-target snapping, and object-to-object fixture snapping.

### Bug Fixes
- Fixed Windows OpenGL 3.3 `wglGetProcAddress` sentinel-pointer checks (`0..=3`, `usize::MAX`) and `Gtk.GLArea` desktop GL setup for live 3D rendering on Windows 11.
- Fixed doors and windows losing wall references across Undo/Redo (`copy.deepcopy` memo + `wall_id` fallback).
- Fixed accidental wall/object jumping on single clicks and Shift-clicks via a 4 px drag threshold.
- Fixed 3D outer wall miter signs, upward roof-deck extrusion, 180° curved wall inversion, U-shaped concave roof normals, roof/gable level isolation, 3D roof reload visibility, winder stair wedge prisms, spiral stair sweep direction & center pole, U/L-stair upper flight alignment, corner base cabinet countertops, concrete floor shaders, 3D stair floor cutouts, and Linux file chooser double-click opening.

### Packaging & Infrastructure
- Added end-to-end packaging QA automation (`packaging/qa_packaging.py`) and built/silent-install verified Windows Conda `constructor` (`EstiSketch-0.5.0-beta-Windows-x86_64.exe`), Debian `.deb`, and portable Linux `AppImage` installers with bundled native `_native_3d` and `assets_3d`.
- Removed `examples/` installer bundling, added 20 progressive QA house plans (`qa_test_plans/`), and formalized once-per-release cross-platform version locking.

---

## Version 0.4.0-beta
**Date:** 2026-11-23

### Highlights
- **Alpha to Beta Milestone:** EstiSketch graduates from Alpha to Beta (`0.4.0-beta`) with complete 2D architectural drafting, 3D roof geometry, interactive material takeoffs, scaled PDF/SVG output, and cross-platform packaging preparation.
- **Cross-Platform Release Packaging:** Updated `.deb` (Debian/Ubuntu), AppImage (Linux portable bundle), and Windows Conda `constructor` `.exe` installer configurations, backed by automated GitHub Actions release builds.
- **Writable Per-User Settings:** Fixed settings persistence so installed packages store layout and configuration in the user's writable config directory (`~/.config/estisketch` on Linux, `%APPDATA%\EstiSketch` on Windows) instead of the application install directory.

### New Features
- **Architectural Fixtures, Cabinetry, Countertops & Appliances:** Added a 30-symbol procedural `Fixture` catalog with 3-pass AIA Cairo rendering, surface mounting/elevation, straight & arc wall snapping, searchable `FixtureBrowserDialog`, 9-preset `KitchenLayoutDialog`, `draw_cabinet_run` tool, and material takeoff / supplier quote integration.
- **3D Roof Geometry Engine & Complex Roofs:** Unified 3D roof solver supporting gable, hip, asymmetric dual-pitch, L/T-shaped, and multisided roofs, manual roof-line sketching, variable eave overhangs, sloped-top walls, and multi-level plate elevations.
- **Stairs, Winders & Railings:** Straight, L-shaped, U-shaped switchback, winder, and spiral stairs with configurable 2D/3D railings, automatic floor-to-floor rise updates, and room hole cutouts.
- **Interactive Material Takeoff & Cost Estimation:** Comprehensive framing, foundation, exterior sheathing/housewrap, interior finish, flooring, ceiling, roof, stair, and fixture takeoff engine with material management and TXT/CSV/PDF supplier quote exports.
- **Blueprint Tracing, Calibration & Straightening:** Import PNG/JPG blueprint underlays, calibrate scale with two clicks, and apply perspective homography / curvature straightening transforms.
- **Floor Texture Patterns, Wall Finishes & Floor Openings:** Pure-Cairo procedural flooring patterns, per-side wall finishes and baseboards, stair-derived room holes, and first-class `FloorOpening` polygons.
- **Continuous Dimension Chains & Leader Callouts:** Aligned dimension strings with exact segment length editing, baseline snapping, and leader callout arrows.
- **Level Ghosting & Compass Rose:** Onion-skinning ghost view of adjacent levels (`Off`, `Below`, `Above`, or explicit level) and an interactive north-azimuth compass overlay synced with print title blocks.
- **Scaled PDF Printing & Vector SVG Export:** Live print preview with drag-to-reposition, architectural/metric scales, multi-level pagination, customizable title block, and scaled vector SVG export.
- **Object Grouping & All Objects Explorer:** Group/ungroup (`Ctrl+G` / `Ctrl+Shift+G`), unit move/rotate/lock/hide, custom names/comments, and unified searchable object management.
- **Precision Snapping:** Edge-to-edge face-flush snapping, curved/arc wall midpoint & tangent snapping, and 0.25" / near-foot wall length snapping.

### Packaging & Infrastructure
- Consolidated Python package metadata into `pyproject.toml` (`EstiSketch.version.__version__` as single source of truth).
- Updated `packaging/build_deb.py` (`0.4.0~beta` Debian versioning, `python3-numpy` dependency, `python3-reportlab` recommendation).
- Updated `packaging/estisketch.spec` and `packaging/build_pyinstaller_appimage.sh` with full `EstiSketch` submodule collection and `settings.json` data bundling.
- Fixed Windows Conda `constructor` pipeline (`conda-recipe/meta.yaml`, `conda-recipe/bld.bat`, `construct.yaml`, `menu/estisketch-menu.json`, `packaging/make_ico.py`, `packaging/build_windows_installer.ps1`, `pixi.toml`).
- Added `.github/workflows/release.yml` to run tests and build `.deb`, `.AppImage`, and Windows `.exe` installers on release tags.

---

## Version 0.3.0-alpha
**Date:** 2026-01-25

### Highlights
- **Foundation Design**: comprehensive tools for designing footers and concrete slabs.
- **Improved Workflow**: Refactored toolsets with "Main" category streamlining access to core tools.
- **Rendering Upgrades**: Seamless footer connections and concrete material hatching.

### New Features
- **Foundation Footers**: Configure footers on walls with adjustable width and depth.
- **Symbolic Walls**: Option to render only the footer (hides wall body) for foundation plans.
- **Concrete Slabs**: "Draw Rooms" tool now supports Slab mode with hatching, thickness, and reinforcement settings.
- **Interactive Foundations**: Footers and slabs are selectable and editable via the properties panel.
- **Refactored Toolsets**: Renamed "Basic" to "Main" and integrated Foundation tools for a unified workflow.

### Bug Fixes
- Fixed footer rendering position (removed double transformation offset).
- Removed internal miter lines for seamless footer corner connections.
- Corrected footer extension logic for free-standing wall ends.

---


## Version 0.2.0-alpha
**Date:** 2026-01-14

### Highlights
- **Curved Walls**: Draw curved/arc walls with Shift+C during wall creation, edit curvature via drag handle or properties panel
- **Toolset Selector**: Dropdown to switch between tool categories (Basic, Annotation, Foundation, Roof, Interior Design)
- **Enhanced Properties Panel**: Edit curved wall radius, bulge, and arc length directly

### New Features
- **Curved Walls** - Integrated into wall tool, press Shift+C after 2nd point to create 3-point arc walls with live preview and radius display
- **Curved Wall Editing** - Edit via arc midpoint drag handle or properties panel (radius, bulge, arc length)
- **Convert Walls** - Right-click context menu to convert between curved and straight walls
- **Toolset Selector** - Dropdown in toolbar to switch between tool categories
- **Tab-to-Cycle Selection** - Press Tab to cycle through overlapping objects at mouse position
- **Status Bar Hints** - Context-aware tool usage hints in status bar
- **Dirty Indicator** - Green/red circle showing save state

### Bug Fixes
- Fixed windows and doors now drawn tangent to curve on curved walls
- Fixed rendering artifact where circles/arcs displayed unwanted lines to dimensions
- Fixed multi-type selection now enables all applicable property tabs
- Fixed dimension moving no longer resets angle and length
- Fixed arc endpoint editing maintains sagitta when endpoints moved
- Fixed circle/arc dragging - objects can now be moved by dragging

### Known Limitations
- Some placeholder toolsets (Foundation, Roof) have limited tools until full implementation
- Undo/Redo may have edge cases in complex scenarios

---

## Version 0.1.0-alpha
**Date:** 2025-12-30

### Highlights
- **First Alpha Release:** The core functionality for sketching walls, rooms, doors, and windows is available.
- **Improved Code Quality:** Resolved major static analysis issues and critical import errors to ensure stability.
- **New Features:**
  - **Wall Length Input:** Precise wall length entry via dialog.
  - **Packaging:** Project is now structured as a proper Python package.
  - **Testing:** Basic test suite established.

### Known Limitations
- Sidebar width behavior on resize may need further tuning.
- Some minor lint warnings (whitespace/comments) remain but do not affect functionality.
- Undo/Redo is implemented but may have edge cases in complex scenarios.

---

## Installation
- **Debian / Ubuntu (`.deb`):**
  ```bash
  sudo apt install ./dist/estisketch_1.0.1_amd64.deb
  ```
- **Linux Portable (`AppImage`):**
  ```bash
  chmod +x dist/EstiSketch-1.0.1-x86_64.AppImage
  ./dist/EstiSketch-1.0.1-x86_64.AppImage
  ```
- **Linux (`Flatpak`):**
  ```bash
  flatpak install --user dist/EstiSketch-1.0.1-x86_64.flatpak
  ```
- **Windows (`.exe` Installer):** Download and run `EstiSketch-1.0.1-Windows-x86_64.exe` from the Releases page.
- **From Source (pip):**
  ```bash
  pip install .
  estisketch
  ```

## How to Contribute
Please report any bugs or feature requests to the issue tracker.
