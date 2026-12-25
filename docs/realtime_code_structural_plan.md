# Real-Time Structural Sizing & Building/Electrical Code Guidance Plan

**Target Windows:** Stage 7 (`v2.0` — Host Foundations & Pro Residential Guidance) and Stage 8 (`v2.1+` — Commercial Code & Engineered Structural Add-On)  
**Status:** Planned / Architectural Specification (Do not implement until scheduled stage)  
**Related Docs:** [unified_master_plan.md](unified_master_plan.md), [../TODO.md](../TODO.md), [native_raytracer_plan.md](native_raytracer_plan.md), [3d_asset_library_plan.md](3d_asset_library_plan.md), sibling `estisketch-pro/TODO.md`

---

## 1. Executive Summary

This specification defines a phased, two-speed architecture for **Preliminary Design Guidance & Pre-Check** covering:

- **Structural Sizing:** Fast 1D deterministic residential beam/joist/rafter/header checks (`v2.0` Pro) and asynchronous 3D engineered frame/load-path analysis (`v2.1+` Commercial Add-On via `PyNiteFEA`).
- **Building & Fire-Life-Safety Codes:** Prescriptive residential **IRC** guidance (`v2.0` Pro) and commercial/multifamily **IBC** occupancy, egress, fire-rating, and ADA guidance (`v2.1+` Commercial Add-On).
- **Electrical Codes:** Residential **NEC** and **IEC 60364** receptacle placement, GFCI/AFCI zoning, wet-zone overlays, and optional panel/circuit sizing (`v2.0` Pro), plus 3-phase feeders, derating, conduit fill, and IEC selectivity/annex packs (`v2.1+` Commercial Add-On).

Existing architectural layout validation (`src/EstiSketch/geometry/design_checks.py`, 11 checks) stays **100% free** in `EstiSketch` and is upgraded into a live, non-blocking inspector backed by a versioned Plugin Hook API.

> **Important Liability Framing:** All UI panels, status-bar badges, overlays, and PDF/text exports must be labeled **"Preliminary Design Guidance & Pre-Check"** (never *"Code Compliance Certification"* or *"Stamped Engineering Approval"*). Every report and inspector header must display a clear disclaimer requiring final verification by the Authority Having Jurisdiction (AHJ) and a licensed PE/SE where applicable.

---

## 2. Product Tier & Packaging Split

| Capability | EstiSketch Core (`v2.0`, MIT — Free) | EstiSketch Pro (`v2.0` — Stage 7, Commercial Add-On) | Commercial Code & Engineered Structural Add-On (`v2.1+` — Stage 8, Separate Paid Add-On) |
|---|---|---|---|
| **Core Models & Live Inspector** | Upgraded `LayoutIssue`, canonical `Room.room_type` trait catalog, Plugin Hook API (`plugins/api.py`), debounced live runner, non-blocking Code & Design Inspector (`Dialogs/layout_checks_dialog.py`), status-bar issue count pill | Registers rule providers, jurisdiction profiles, overlays, and quick-fix actions into Core Inspector | Registers commercial rule providers, structural solver jobs, and 3D diagram overlays into Core Inspector |
| **Architectural Checks** | Existing 11 geometric layout checks running live in real time | Prescriptive IRC checks: bedroom/basement egress windows & wells, stair rise/run/headroom/width, habitable light/ventilation ratios, tempered glazing zones, garage-to-habitable fire-separation walls/doors | IBC occupancy groups (`A`, `B`, `E`, `M`, `R-1`/`R-2`, `S`), occupant load calc, egress width & travel-distance pathfinding, fire-rated corridors/assemblies, ADA turning & clearance overlays |
| **Structural Sizing & Analysis** | Free geometry metadata (`Room.room_type`, `Beam`, `Column`, `Wall`, openings) | Fast 1D deterministic beam/joist/rafter/header sizing (bending, shear, bearing, $L/360$ & $L/240$ deflection) tied to room live loads & Pro takeoffs | Gravity tributary load-path tracer (roof → headers/walls → beams/girders → columns → footings), async `PyNiteFEA` (base install, no `pyvista`/`vtk`) 3D solver, color-coded OpenGL 3.3 / Cairo utilization & BMD/SFD/deflection diagrams, structural centerline IFC export |
| **Electrical Guidance** | Free electrical/fixture symbols in `fixtures_catalog.py` | **Stage A:** NEC 210.52 wall/countertop spacing traversal, GFCI/AFCI/Dual-Function zones, IEC 60364-7-701 wet-zone overlays (Zones 0/1/2), BOM dedicated circuits/breakers. **Stage B:** Optional panel-to-fixture circuit graph, routed wire runs, AWG/mm² breaker check, >3%/5% voltage drop, NEC Art. 220 / 2026 NEC Art. 120 service load estimate | 3-phase feeders, conduit fill, ambient temperature & bundling derating, motor/HVAC load calcs, IEC short-circuit thermal withstand & breaker selectivity, country-specific IEC annex packs (e.g., BS 7671, NF C 15-100) |
| **Jurisdiction Profiles** | Host selection/discovery hook & persistence | Versioned external TOML/JSON profiles (`irc_2021`, `irc_2024`, `nec_2020`, `nec_2023`, `nec_2026`, `iec_60364_base`) + user-clonable local overrides | Commercial/national profile extensions & annex packs |

### Packaging Boundaries
- **`EstiSketch` (public MIT repo):** Contains zero Pro rule tables, zero code-edition profiles, zero licensing checks, and zero `PyNiteFEA` dependency.
- **`estisketch-pro` (private commercial add-on):** Contains Stage 7 (`v2.0`) residential IRC, NEC, and IEC 60364 guidance plus Pro BOM/takeoff integration (`TakeoffEngine/{wall_framing,structural,electrical}.py`).
- **Separate Commercial Code & Engineered Structural Add-On (`v2.1+` — Stage 8):** Ships IBC commercial/multifamily rules, advanced 3-phase electrical engineering, `PyNiteFEA` 3D structural analysis, and structural centerline IFC export outside `estisketch-pro` so standard residential Pro stays fast, lightweight, and dependency-lean.

---

## 3. Two-Speed Engine Architecture

```text
EstiSketch Plan Edits (walls, rooms, beams, openings, fixtures)
        │
        ▼ (debounced on idle / geometry change)
┌──────────────────────────────────────────────────────────────────────┐
│ Fast Real-Time Layer (< 5 ms target per edit, zero scipy/VTK)        │
│   rust/crates/estisketch_code_engine  (pure Rust, headless)          │
│   exposed via rust/crates/estisketch_3d_py (PyO3 abi3-py310)         │
│                                                                      │
│   • Wall-line & countertop receptacle traversal (NEC 210.52)         │
│   • Egress window, stair, glazing & garage-separation geometry       │
│   • Adjacent-room boundary & fire-separation detection               │
│   • IEC 60364-7-701 bathroom wet-zone polygons (Zones 0/1/2)         │
│   • 1D continuous-beam Direct Stiffness Method (DSM) solver          │
│     (custom Rust DSM or MIT/Apache-2.0 crate e.g. ricemath-beams)    │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ Structured LayoutIssue[] + overlays
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│ Host Presentation Layer (non-cluttered UI, printing=True safe)       │
│   • Status-bar issue count pill (Errors / Warnings / Info)           │
│   • Non-blocking Code & Design Inspector (layout_checks_dialog.py)   │
│   • 2D Cairo & 3D OpenGL 3.3 diagnostic overlays                     │
│   • PropertiesDock & Contextual Action Bar quick-fix buttons         │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ Only when Structural workspace open
                                │ or member exceeds IRC prescriptive limit
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│ Background Engineered Solver Layer (v2.1+ Stage 8, async/on-demand)  │
│   Python worker thread + PyNiteFEA (MIT, base install — NO PyVista)  │
│   Polled via GLib.timeout_add (mirroring estisketch_3d_rt job loop)  │
│                                                                      │
│   • Gravity tributary load-path tracer:                              │
│     roof -> headers/walls -> beams/girders -> columns -> footings    │
│   • Multi-span frames, trusses, cantilevers, point loads, shear walls│
│   • Utilization ratios + SFD/BMD/deflection data for native GL/Cairo │
│   • Structural centerline IFC export (RISA / Enercalc / ForteWEB)    │
└──────────────────────────────────────────────────────────────────────┘
```

### Design Rationale
1. **Zero UI jank during drafting:** All interactive geometry checks and 1D continuous-beam sizing run in pure Rust under `< 5 ms` without importing `scipy`, `numpy`, or GTK.
2. **Optional heavy solver isolation:** `PyNiteFEA` (base install only—strictly excluding `pyvista`/`vtk`) runs only inside the post-`v2.0` add-on on a background worker thread, keeping base installers small and GTK 4 responsive.
3. **Headless testability (`AGENTS.md`):** Both `estisketch_code_engine` and Python rule/load-path adapters remain completely free of `gi`, `Gtk`, and `cairo` imports so they run cleanly under `cargo test` and headless `pytest`.

---

## 4. Data Schemas, Contracts & Persistence

### 4.1 Upgraded `LayoutIssue` Schema (`src/EstiSketch/geometry/design_checks.py`)
Existing fields are preserved for full backwards compatibility; new fields default cleanly:

```python
@dataclass(frozen=True)
class LayoutIssue:
    category: str              # e.g. "layout", "egress", "structural", "electrical", "fire", "ada"
    severity: str              # "error" | "warning" | "info"
    message: str               # Original plain-English guidance (never verbatim code text)
    level_id: str = ""
    location_in: Point | None = None
    object_id: str = ""
    rule_id: str = ""          # Stable rule identifier, e.g. "irc.egress.window_clear_area"
    standard: str = ""         # e.g. "Core", "IRC 2021", "NEC 2023", "IEC 60364-7-701", "IBC 2024"
    section_ref: str = ""      # Short citation only, e.g. "Check IRC R310.2"
    quick_fix_hint: str = ""   # Actionable hint or registered quick-fix action ID
    overlay_geometry: tuple[dict[str, object], ...] = ()  # 2D/3D diagnostic primitives (inches)
```

### 4.2 Canonical `Room.room_type` Trait Catalog
Freeform `Room.name` / `Room.custom_name` remain user-editable display labels so arbitrary names (*"Mom's Suite"*, *"Mud Room"*, *"Bonus"*) never break code checks. Each `Room` carries an optional canonical `room_type` key mapped to immutable traits:

- `habitable: bool`
- `sleeping: bool`
- `wet_location: bool`
- `conditioned: bool`
- `garage: bool`
- `exterior: bool`
- `default_live_load_psf: float` (e.g., `30.0` sleeping, `40.0` living/kitchen/bath/decks, `50.0` garage, `10.0`/`20.0`/`30.0` attics depending on storage/access)
- `ibc_occupancy: str` (e.g., `"R-3"`, `"R-2"`, `"B"`, `"S-1"`, `"A-2"`, `"M"`, `"E"`)

Backwards-compatible XML persistence in `src/EstiSketch/project_io.py`: serialize `<RoomType>` only when explicitly set, defaulting legacy files gracefully via non-destructive inference (leaving user names untouched).

### 4.3 Plugin Live Design & Code Checker Hook API (`src/EstiSketch/plugins/api.py`)
Extend `PluginContext` with backwards-compatible registrations (leaving `PLUGIN_API_VERSION` compatible or bumping cleanly with shims):

- **Rule Provider (`register_code_rule_provider`):** Returns a callable `(snapshot, profile_id) -> list[LayoutIssue]` run off the draw path on debounced edits. Fault-isolated so plugin exceptions report gracefully without crashing the host.
- **Jurisdiction Profile Provider (`register_jurisdiction_profile`):** Registers external TOML/JSON profile paths and metadata for the profile selector.
- **Diagnostic Overlay Provider (`register_diagnostic_overlay_provider`):** Supplies 2D Cairo and 3D OpenGL 3.3 overlays (e.g., receptacle gap spans, wet zones, egress paths, structural utilization colors, shear/moment curves). Must be skipped when `printing=True` unless the user explicitly enables a *"Pre-Check Printout"* toggle.
- **Quick-Fix Action Hook:** Resolves registered fix IDs from `LayoutIssue.quick_fix_hint` so selecting an issue highlights the object and exposes safe, undo-snapshotted fixes in `PropertiesDock` and the Contextual Action Bar.

### 4.4 External Versioned Jurisdiction Profile Format (TOML/JSON)
Code thresholds and local amendments live outside source code in versioned data files (shipped profiles + user-editable clones inside `get_config_dir() / "jurisdictions/"`):

- `irc_2021.toml`, `irc_2024.toml`
- `nec_2020.toml`, `nec_2023.toml`, `nec_2026.toml`
- `iec_60364_base.toml` *(plus post-`v2.0` national annex packs such as BS 7671, NF C 15-100)*

```toml
[meta]
id = "irc_2024_sample_local"
base_profile = "irc_2024"
label = "IRC 2024 (Local Amendment Example)"
units = "imperial"
disclaimer = "Preliminary design guidance only; verify with AHJ / licensed PE-SE."

[structural]
snow_load_psf = 40.0
frost_depth_in = 36.0
floor_deflection_limit_div = 360
roof_deflection_limit_div = 240

[egress]
sleeping_min_clear_area_sqft = 5.7
grade_floor_min_clear_area_sqft = 5.0
min_clear_height_in = 24.0
min_clear_width_in = 20.0
max_sill_height_in = 44.0

[electrical]
standard = "nec_2023"
wall_max_spacing_in = 72.0
min_wall_segment_for_outlet_in = 24.0
countertop_max_spacing_in = 24.0
countertop_min_segment_in = 12.0
afci_habitable_enabled = true
gfci_wet_zones_enabled = true

[amendments]
# Override thresholds cleanly without changing Rust/Python code.
garage_afci_required = false
```

*Note: Numerical values above illustrate schema structure only and must be validated against official published standards without copying copyrighted text or tables.*

### 4.5 Non-Cluttered UI Flow
No permanent main-toolbar icons are added. All interactions reuse established EstiSketch UX patterns:
- **Status Bar:** Compact clickable issue-count pill (e.g., `0 err · 2 warn`) opening/focusing the inspector.
- **Non-Blocking Dock / Panel:** Upgraded `Dialogs/layout_checks_dialog.py` **Code & Design Inspector** with category/severity filters, standard & section citation badges, jurisdiction profile selector, disclaimer banner, and click-to-select/zoom.
- **Menus & Palette:** `Tools → Check Architectural Layout...` and `Ctrl+K` Command Palette entries (`Code & Design Inspector`, `Jurisdiction Profile`, overlay toggles, `Run 3D Structural Pre-Check`).
- **Contextual Fixes:** Selecting an issue selects the target object and exposes one-click quick fixes inside `PropertiesDock` and the Contextual Action Bar.

---

## 5. Strict Licensing, Copyright, Liability & Codebase Guardrails

### 5.1 Dependency License Policy
- Only **MIT**, **Apache-2.0**, and **BSD** dependencies are permitted across both MIT Core (`EstiSketch`) and commercial add-ons (`estisketch-pro` and the `v2.1+` Commercial Code & Engineered Structural Add-On).
- **Explicitly Prohibited Solvers (AGPL/GPL/Non-Commercial):** `OpenSeesPy`, `Stabileo`, `Frame3DD`, `Open//Structures`, and `AnaStruct`.
- Approved solver stack:
  - Fast 1D real-time sizing: custom pure-Rust DSM module or MIT/Apache-2.0 crate (e.g., `ricemath-beams`).
  - Post-`v2.0` 3D structural solver: **`PyNite` (`PyNiteFEA`, MIT)**, **base install only** (strictly no `pyvista`/`vtk` extras).

### 5.2 Code-Text Copyright Policy
- **Zero verbatim code text:** Never embed ICC (IRC/IBC), NFPA (NEC), or IEC prose, paragraphs, footnotes, or copyrighted span/ampacity tables directly in source code or shipped TOML/JSON files.
- Encode only numerical engineering thresholds, geometric rules, and physics formulas.
- Write original, concise plain-English guidance messages accompanied by short section citations only (e.g., *"Check IRC R310.2"*, *"Check NEC 210.52(A)"*, *"Check IEC 60364-7-701"*).

### 5.3 Engineering Liability Boundary
- Never advertise or label results as *"Code Compliant"*, *"Certified"*, or *"Approved"*.
- Use consistent **"Preliminary Design Guidance & Pre-Check"** branding across the inspector header, status-bar pill tooltip, overlays, and exported PDF/TXT/JSON summaries.
- Embed an explicit AHJ / licensed PE-SE verification disclaimer on every generated pre-check report and structural handoff export.

### 5.4 Codebase Invariants (`AGENTS.md`)
- **Headless core separation:** Zero `gi`, `Gtk`, or `cairo` imports inside `geometry/design_checks.py`, `estisketch_code_engine`, jurisdiction profile loaders, electrical graph solvers, or load-path/`PyNiteFEA` wrappers.
- **Internal units:** All model coordinates and geometry remain in **inches** (`float`), converting only at display/solver/export boundaries.
- **Persistence & Undo safety:** Backwards-compatible XML fields in `src/EstiSketch/project_io.py`; every quick-fix action respects locked layers/objects, pushes a coherent undo snapshot, and emits `content-changed`.
- **Print hygiene:** Diagnostic overlays are suppressed when `printing=True` unless the user explicitly enables a Pre-Check Printout export option.

---

## 6. Phased Implementation Plan

### Phase C0 — `v2.0` Host Foundation (`EstiSketch` Core, MIT Free)
- Define canonical `Room.room_type` trait catalog (keeping `Room.name` / `custom_name` freeform) with backwards-compatible XML persistence in `src/EstiSketch/project_io.py` and selector in `RoomPropertiesWidget`.
- Upgrade `LayoutIssue` in `src/EstiSketch/geometry/design_checks.py` with `rule_id`, `standard`, `section_ref`, `quick_fix_hint`, `overlay_geometry`, and category helpers while keeping all 11 existing checks green.
- Extend `src/EstiSketch/plugins/api.py` with backwards-compatible rule provider, jurisdiction profile, diagnostic overlay (`printing=True`-safe), and quick-fix hooks.
- Add a debounced live runner, compact status-bar issue pill, and upgraded non-blocking **Code & Design Inspector** (`Dialogs/layout_checks_dialog.py`) running the 11 free geometric checks live.

### Phase C1 — `v2.0` Core Engine (Rust `estisketch_code_engine` + Jurisdiction Profiles)
- Create pure-Rust `rust/crates/estisketch_code_engine` (exposed via PyO3 `abi3-py310` bindings in `rust/crates/estisketch_3d_py`) targeting `< 5 ms` per edit with zero `scipy` dependency.
- Implement deterministic geometry kernels (wall-line segment traversal, adjacent-room boundary detection, wet-zone polygon generation) and a 1D continuous-beam Direct Stiffness Method (DSM) solver (bending, shear, bearing, $L/360$ & $L/240$ deflection).
- Build external TOML/JSON Jurisdiction Profile loader + inheritance/override resolver (`irc_2021`, `irc_2024`, `nec_2020`, `nec_2023`, `nec_2026`, `iec_60364_base`) with user cloning/editing inside `get_config_dir() / "jurisdictions/"`.

### Phase C2 — `v2.0` Pro: Real-Time Residential IRC Structural & Architectural Guidance (`estisketch-pro`)
- Map `Room.room_type` live loads (`30` sleeping, `40` living/kitchen/bath/decks, `50` garage, `10`/`20`/`30` attic) to `Beam`, `Column`, `Wall`, and opening headers.
- Run live 1D beam/joist/rafter/header span, shear, bearing, and deflection warnings integrated with `TakeoffEngine/{wall_framing,structural}.py`.
- Implement prescriptive IRC architectural rules: bedroom/basement egress windows & wells, stair rise/run/headroom/width, habitable light/ventilation ratios, tempered glazing zones, and garage-to-habitable fire-separation walls/doors (feeding directly into drywall/door takeoffs).
- Wire contextual quick-fix actions into `PropertiesDock` and the Contextual Action Bar.

### Phase C3 — `v2.0` Pro: Real-Time Residential NEC & IEC 60364 Electrical Guidance (`estisketch-pro`)
- **Stage A (Geometry & Room-Zone Driven — no circuit graph required):**
  - NEC 210.52 wall-line traversal (breaking at doors, fireplaces, stationary appliances, floor-to-ceiling cabinets) flagging `>= 24"` segments without outlets and `> 6 ft` spacing along floor lines; kitchen countertop `12"` segment / `2 ft` spacing traversal.
  - Room-zone GFCI / AFCI / Dual-Function flags using `Room.room_type` and existing symbols in `fixtures_catalog.py` (`outlet_duplex`, `outlet_gfci`, `outlet_quad`, `outlet_240v`, `outlet_weatherproof`, `electrical_panel`, `electrical_subpanel`, `smoke_detector`, etc.).
  - IEC 60364-7-701 automatic bathroom wet-zone overlays (Zones 0/1/2 around tubs/showers, `60 cm` Zone 2 boundary, socket & IP rating warnings).
  - Auto-feed required dedicated 20A circuits (kitchen small-appliance, bathroom, laundry, garage) and GFCI/AFCI breaker types into `TakeoffEngine/electrical.py` BOMs.
- **Stage B (Lightweight Residential Circuit & Panel Graph):**
  - Optional panel-to-fixture circuit assignment and orthogonal/wall-routed wire run estimation.
  - AWG (NEC) and mm² (IEC) conductor-to-breaker checks, voltage-drop warnings (`> 3%` branch / `> 5%` total), and residential service load estimate (NEC Art. 220 / 2026 NEC Art. 120).

### Phase C4 — `v2.1+` Add-On: IBC Commercial & Advanced Electrical Pack *(Separate Commercial Add-On)*
- IBC occupancy groups (`A`, `B`, `E`, `M`, `R-1`/`R-2`, `S`), occupant load calculations, egress width and travel-distance pathfinding, fire-rated wall/corridor assemblies, and ADA turning/clearance overlays.
- Advanced NEC & IEC engineering: 3-phase feeders, conduit fill, ambient temperature & bundling derating, motor/HVAC load calculations, IEC short-circuit thermal withstand & breaker selectivity, and national IEC annex packs (e.g., BS 7671, NF C 15-100).

### Phase C5 — `v2.1+` Add-On: Engineered 3D Structural Analysis & PE/SE Handoff *(Separate Commercial Add-On)*
- Gravity tributary-area & load-path tracer (roof → headers/walls → beams/girders → columns → footings).
- Background Python worker integrating **`PyNiteFEA` (MIT, base install only — no `pyvista`/`vtk`)** off the GTK main thread (polled via `GLib.timeout_add`) for multi-span frames, trusses, cantilevers, stacked point loads, and shear walls.
- Color-coded structural utilization ratios (green/yellow/red) and shear/moment/deflection diagrams rendered natively in OpenGL 3.3 (`estisketch_3d_gl`) and 2D Cairo (respecting `printing=True`).
- Preliminary engineering pre-check PDF summary with mandatory AHJ / PE-SE disclaimers, plus **structural centerline IFC export** for RISA, Enercalc, and ForteWEB handoff.

---

## 7. Verification Matrix

| Phase | Verification Focus | Target Suites |
|---|---|---|
| **C0** | Legacy XML round-trip (`room_type` optional), all 11 existing layout checks pass, upgraded `LayoutIssue` fields, plugin hook fault isolation, `printing=True` hides diagnostic overlays | `tests/test_design_checks.py`, `tests/test_plugin_host.py`, `tests/test_project_io.py` |
| **C1** | Closed-form analytical benchmarks for 1D DSM solver (simply supported, cantilevered, continuous multi-span uniform/point loads), `< 5 ms` perf budget on typical house, TOML/JSON profile inheritance & override validation | `cargo test --manifest-path rust/Cargo.toml` (`estisketch_code_engine`), `tests/test_jurisdiction_profiles.py` |
| **C2** | Live-load mapping by `room_type`, beam/header deflection & bearing thresholds, egress window/well & stair checks, tempered glazing & garage fire-separation takeoff links, undo-safe quick fixes | `estisketch-pro/tests/test_irc_guidance.py` |
| **C3** | NEC 210.52 wall-break traversal (doors/cabinets/fireplaces), kitchen countertop traversal, GFCI/AFCI zone rules, IEC 60364-7-701 Zone 0/1/2 geometry, BOM breaker feed, Stage B voltage drop & service load calc | `estisketch-pro/tests/test_electrical_code_guidance.py` |
| **C4** | IBC occupant load & egress travel-distance pathfinding, fire-rating continuity, ADA 60" turning circle checks, 3-phase feeder/derating/conduit-fill & IEC selectivity formulas | Add-on headless `pytest` + Rust unit tests |
| **C5** | Tributary load-path conservation (`sum(footing reactions) == sum(applied gravity loads)`), `PyNiteFEA` benchmark parity vs. analytical frames (confirming zero `pyvista`/`vtk` import), structural centerline IFC schema smoke check, license/copyright/disclaimer audit | Add-on headless `pytest` + IFC validation tests |
