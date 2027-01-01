# EstiSketch ![Version](https://img.shields.io/badge/Version-1.3.0-brightgreen) [![Website](https://img.shields.io/badge/Website-www.estisketch.com-blue)](https://www.estisketch.com) [![YouTube Tutorials](https://img.shields.io/badge/YouTube-Tutorial%20Series-red)](https://www.youtube.com/playlist?list=PLElp3jjt_wdc)

> **EstiSketch v1.3.0**: Open-core GTK4 + Rust 2D/3D architectural drafting with an OpenGL 3.3 real-time viewport, opt-in native CPU preview ray tracing, Blender Live Sync, Light/Dark/Warm Vellum/Blueprint themes, shed design tools (skid foundations, barn swing doors, T-111 siding, bare studs), Smart Guides & grid snapping, 3D section cuts & saved camera views, trim & wall tile, associative/radial dimensions, interactive guided tour, 149 fixtures, 29 PBR materials, local MCP automation, and fit-to-page PDF printing. Report bugs or feedback on our issue tracker.

EstiSketch is a GTK4-based 2D/3D architectural drafting and building estimation tool designed for contractors, builders, and designers to draft multi-story floor plans, inspect real-time 3D models, preview ray-traced stills, sync live with Blender, and produce PDF/SVG construction prints.

**Website, Downloads & Video Walkthroughs:** Visit [www.estisketch.com](https://www.estisketch.com) for screenshots, documentation, and installers, or watch the 5-part [EstiSketch Core Tutorial Series](https://www.youtube.com/playlist?list=PLElp3jjt_wdc) on the [@estisketch YouTube channel](https://www.youtube.com/@estisketch).

## Current Features

### Workspace, UI Flow & Discoverability
- **Intent-Based Header Menus**: Left `File` (documents, Import, Export) and `Tools` (Command Palette, Project Summary, Building Units, Layout Checks, Wall Cleanup, Local MCP Server, plus optional Estimating/Pro sections when enabled) paired with the right-side `☰` App Menu (Add-on Manager, Settings, Help, Welcome Panel, Video Tutorials, Updates, About).
- **Unified Single-Row 2D Toolbar**: Core 1-click tools (`Select (V)`, `Pan (P)`, `Draw Walls (W)`, `Draw Rooms (R)`, `Floor Opening (O)`, `Doors (D)`, `Windows (A)`, `Stairs (S)`) plus 5 labeled `▾` flyout groups (**Structural Elements**, **Interior & Cabinets**, **Roof Tools**, **Annotation Tools**, **2D Drafting & Shapes**) with sibling-tool tooltip hints.
- **Contextual Action Bar & `Ctrl+K` Command Palette**: Floating top-of-canvas pill bar surfacing active drawing/selection actions, paired with a global fuzzy Command Palette (`Ctrl+K` / `Tools -> Command Palette...`) indexing tools, 3D modes, settings, and plugin commands.
- **Streamlined Properties Dock**: Inline Name/Layer/Notes identity bar, contextual quick actions, compact pill switcher for mixed-type selections, and smart Building Units visibility.
- **Global Imperial & Metric Units**: Status-bar quick Measurement Units switcher (`feet_inches`, `m`, `cm`, `mm`) with unit-aware Settings, roof degree (`°`) pitches, room tags, summaries, and near-foot / near-meter snapping.
- **Themes, Customizable Workspace & Guided Tour**: Light/Dark/System UI themes, Light/Dark/Warm Vellum/Blueprint 2D canvas styles, Color-by-Layer, customizable line weights, dock side & toolbar density settings, pinned shortcuts, and an interactive step-by-step beginner tour from the Welcome Panel.

### Wall, Room, Structure & Multi-Family System
- **Draw Walls (W), Curved Arc Walls (`Shift+C`) & Shed Framing**: Mitered corners (including 3-way T-junctions and mixed-thickness walls), live grid/Smart Guide/polar/endpoint/face-flush/tangent snapping, inline length typing, sloped-top walls, bare-stud interior walls with optional insulation, T-111 vertical grooved siding, and per-side wall finishes with baseboards, crown molding, and wall tile.
- **Wall Cleanup & Auto-Heal (`Tools -> Clean Up & Heal Walls...`)**: Removes degenerate stubs, heals near-miss corner/T-junction gaps, and merges collinear wall chains while preserving hosted openings.
- **Draw Rooms (R), Foundations & Floor Openings (O)**: Double-click inside closed wall loops to auto-generate rooms, flag foundation slabs, footers (ground-floor only), or timber skid foundations for sheds, or cut manual atriums/stairwell voids.
- **Columns, Beams & Railings**: Column / Post (`Shift+P`), Column Arrays (`Shift+E`), structural Beams (`Shift+B`) with roof-fitting/post trimming, and standalone Railings / Guardrails (`Shift+G`) in 5 styles (`baluster`, `cable`, `glass`, `horizontal_slat`, `solid_half_wall`).
- **Light Multi-Family Mode (`Tools -> Building Units (Multi-Family)...`)**: 1–4 unit duplex/triplex/quadplex tagging, mirrored/linked duplication, and unit overlays.

### Openings, Stairs, Roofs & 3D Asset Ecosystem
- **Doors (D) & Windows (A)**: Straight and curved wall placement ghosts, swing/orientation controls, single/double barn swing doors, double bi-fold doors, pocket-door cavities, custom width/height entry, and smart label collision avoidance.
- **5 Stair Geometries (S)**: Straight, L-shaped, U-shaped, winder, and spiral stairs with automatic floor-to-floor rise calculations, guardrails, and synced upper-level cutouts.
- **Unified Roof Solver**: Gable, hip, half-hip, asymmetric dual-pitch, L/T/U-shaped, multisided, conical, and cathedral roofs; right-click porch floors for single-pitch shed/porch roofs with automatic tie-in detection and open ceilings; manual ridge/hip/valley/eave sketching (`Shift+L`).
- **149 Fixtures Across 14 Categories**: Sculpted `.glb` & parametric cabinetry, appliances, plumbing, furniture, electrical outlets/switches/panels, lighting, HVAC registers/diffusers/thermostats/mini-splits, decor, and outdoor items with Grid/List browser, 3D/2D previews, Favorites/Recents, 9-preset Kitchen Layout Wizard (`K`), and `Draw Cabinet Run` (`Shift+K`).
- **29 PBR Materials, 15 Floor Patterns & Custom Imports**: Guided 3D asset import wizard for editable multi-material `.obj`/`.mtl` and `.glb`/`.gltf` fixtures (`File -> Import -> 3D Fixture / Model...`), `.esk-pack` asset pack manager, and external image texture, PBR folder, or `.mtl` library import (`File -> Import -> PBR Material / Texture...`).

### 3D Rendering & Visualization Tiers
1. **Default OpenGL 3.3 Real-Time Viewport (`estisketch_3d_gl`)**: Hardware-accelerated interactive drafting & WASD walkthroughs with Cook-Torrance GGX PBR shading, normal/roughness maps, anisotropic filtering, SSAO, compass-synced shadows, interior artificial point lights & emissive fixture diffusers, realistic upper-story ceilings/soffits, interactive 3D section cuts, built-in saved camera views, 3D framing/post footing overlays, Textured/Clay/Sketch/X-Ray modes, direct 3D editing, Paint Brush (`B`), and Wavefront `.obj` export.
2. **Opt-In Native CPU Preview Ray Tracing (`estisketch_3d_rt`)**: Zero-dependency multi-threaded Rust CPU path tracer (no external C++ denoiser libraries required in Free builds) with shared binned-SAH BVH, multi-bounce GI with window light portals, and Preetham physical sun & sky. Launch via `File -> Export -> Render Image (Ray Trace)...` or the 3D HUD `Export` panel for progressive `32×32` tile previews up to `1280×720` (`Draft 32 spp` / `Standard 128 spp`), instant `ACES Filmic` / `AgX` / `Reinhard` tone mapping, `-3.0..+3.0 EV` exposure slider, cancellation, and PNG/JPEG export.
3. **Blender 3D Export & Cycles Offline Rendering**: Export sRGB-linear textured `.glb` models (`File -> Export -> 3D Model (.glb)...`) or choose `File -> Export -> Open 3D in Blender...` with live `Ctrl+S` delta sync for advanced offline Cycles/Eevee studio rendering, landscaping, or animation.
4. **EstiSketch Pro Production Rendering (`Render Studio`)**: With the commercial [EstiSketch Pro](https://www.estisketch.com/pro/) add-on enabled, **Render Image (Ray Trace)...** upgrades to a non-blocking background queue supporting 1080p/2K/4K & `Presentation (512 spp)`, pure-Rust À-Trous AOV denoising (`Off`/`Subtle`/`Balanced`/`Strong`), curated compass-synced lighting presets shared with the 3D `Display` HUD, saved named 3D camera bookmarks with batch **Render All Saved Views**, and **Client Proposal Sheet** PDF/SVG export — alongside automated material/MEP takeoffs, cost bids, schedules, DXF/Excel exports, scaled PDF sets, and Local/BYOK AI floor plans.

### Annotations, Files, Automation & Diagnostics
- **Annotations & Checks**: Linear, radial, diameter, and associative dimensions (`M`), continuous chains (`Shift+M`), leader callouts (`Shift+T`), polylines (`L`), circles (`C`), arcs (`Shift+A`), rotatable text (`T`) with reusable text styles, compass rose, Project Summary (`Tools -> Project Summary...`), and Architectural Layout Checker (`Ctrl+Shift+L`).
- **Open Formats & Blueprints**: Portable `.esk` archives (bundling geometry, views, PBR overrides, underlays, and embedded `.obj`/`.glb` assets), legacy `.xml`, Sweet Home 3D (`.sh3d`) import/export, and blueprint underlay calibration/straightening.
- **Printing & Export (`Ctrl+P` / `Ctrl+E`)**: Built-in fit-to-page PDF printing in Free (upgraded to scaled/tiled multi-sheet sets & proposal sheets in Pro), plus PNG/JPG viewport snapshots.
- **Local MCP Server & Stability**: Zero-dependency local-only Model Context Protocol server (`estisketch --mcp` / `Tools -> Local MCP Server...`), rolling auto-save & crash recovery/reporting, release update checks, and diagnostic zip bug reporting.

## Installation and Usage

### Prebuilt Packages (`.deb`, `AppImage`, `Flatpak`, `Snap`, Windows `.exe`, macOS `.pkg`)
Download the latest installers for Linux, Windows, and macOS at [www.estisketch.com](https://www.estisketch.com/#download) (or [GitHub Releases](https://github.com/andyswings/EstiSketch/releases/latest)):

- **Debian / Ubuntu (`.deb`):**
  ```bash
  sudo apt install ./dist/estisketch_1.3.0_amd64.deb
  estisketch
  ```
- **Linux Portable (`AppImage`):**
  ```bash
  chmod +x dist/EstiSketch-1.3.0-x86_64.AppImage
  ./dist/EstiSketch-1.3.0-x86_64.AppImage
  ```
- **Linux (`Flatpak`):**
  ```bash
  flatpak install --user dist/EstiSketch-1.3.0-x86_64.flatpak
  flatpak run io.github.andyswings.EstiSketch
  ```
- **Linux (`Snap`):**
  ```bash
  sudo snap install --dangerous ./dist/estisketch_1.3.0_amd64.snap
  estisketch
  ```
- **Windows (`.exe`):** Run the Conda `constructor` installer (`EstiSketch-1.3.0-Windows-x86_64.exe`).
- **macOS (`.pkg`, experimental):** Run the combined Universal Conda `constructor` installer (`EstiSketch-1.3.0-MacOSX-universal.pkg`) for both Apple Silicon and Intel Macs, or choose the smaller separate Apple Silicon (`EstiSketch-1.3.0-MacOSX-arm64.pkg`) or Intel (`EstiSketch-1.3.0-MacOSX-x86_64.pkg`) installer. (Unsigned builds: after attempting to open the `.pkg`, go to **System Settings -> Privacy & Security -> Open Anyway**.)

### Run or Build from Source

1. **Clone the Repository:**
   ```bash
   git clone https://github.com/andyswings/EstiSketch.git
   cd EstiSketch
   ```

2. **Install System Dependencies (Debian/Ubuntu):**
   ```bash
   sudo apt install libgirepository-2.0-dev gcc libcairo2-dev pkg-config python3-dev gir1.2-gtk-4.0 python3-pip
   ```

3. **Create a Virtual Environment and Install Python Dependencies:**
   ```bash
   pip install uv
   uv venv .venv
   source .venv/bin/activate
   uv pip install pycairo PyGObject numpy reportlab openpyxl
   ```

4. **Run the Application:**
   ```bash
   python run_dev.py
   ```

### Building Release Packages Locally
- **Debian `.deb`:** `python3 packaging/build_deb.py` -> `dist/estisketch_1.3.0_amd64.deb`
- **Linux AppImage:** `bash packaging/build_pyinstaller_appimage.sh` -> `dist/EstiSketch-1.3.0-x86_64.AppImage`
- **Linux Flatpak:** `python3 packaging/build_flatpak.py` -> `dist/EstiSketch-1.3.0-x86_64.flatpak`
- **Windows `.exe` (on Windows with Conda + `conda-build` + `constructor`):** `powershell -ExecutionPolicy Bypass -File packaging/build_windows_installer.ps1`
- **macOS `.pkg` (on macOS with Conda + `conda-build` + `constructor`):** `bash packaging/build_macos_installer.sh`
- **macOS Universal `.pkg` (on macOS, combining both arch `.pkg` files):** `python3 packaging/build_macos_universal_pkg.py --arm64 dist/EstiSketch-1.3.0-MacOSX-arm64.pkg --x86-64 dist/EstiSketch-1.3.0-MacOSX-x86_64.pkg --output dist/EstiSketch-1.3.0-MacOSX-universal.pkg`

## Contributing
Contributions are welcome!

Fork the repository, make your changes, and submit a pull request.
For major changes, please open an issue first to discuss your ideas.

## License
This project is licensed under the MIT License.
