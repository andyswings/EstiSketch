"""Headless help documentation, tool guides, keyboard shortcuts, and search.

Strictly free of GTK/Cairo imports so all structured help content, tool-hint
integration, and search scoring can be unit-tested without a display server.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .Resources.tool_hints import TOOL_HINTS

SearchKind = Literal["topic", "tool", "shortcut", "tutorial"]


@dataclass(frozen=True)
class HelpSection:
    """One titled subsection inside a help topic."""

    title: str
    body: str
    tips: tuple[str, ...] = ()


@dataclass(frozen=True)
class HelpTopic:
    """Structured documentation guide displayed in the Help Center."""

    topic_id: str
    title: str
    category: str
    summary: str
    keywords: tuple[str, ...]
    sections: tuple[HelpSection, ...]
    related_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class ToolGuideEntry:
    """Contextual reference entry for a canvas tool reusing ``TOOL_HINTS``."""

    tool_id: str
    name: str
    toolset: str
    shortcut: str
    idle_hint: str
    active_hint: str
    notes: str


@dataclass(frozen=True)
class ShortcutEntry:
    """Keyboard shortcut reference entry."""

    keys: str
    action: str
    category: str
    context: str = "2D"


@dataclass(frozen=True)
class TutorialStep:
    """Single numbered step inside a starter tutorial."""

    step_number: int
    title: str
    instruction: str
    tip: str = ""


@dataclass(frozen=True)
class StarterTutorial:
    """Interactive-style walkthrough with optional linked sample project."""

    tutorial_id: str
    title: str
    duration: str
    summary: str
    steps: tuple[TutorialStep, ...]
    recommended_sample_id: str = ""


@dataclass(frozen=True)
class SearchResult:
    """Ranked search match across topics, tools, shortcuts, and tutorials."""

    kind: SearchKind
    target_id: str
    title: str
    subtitle: str
    category: str
    score: int


HELP_TOPICS: tuple[HelpTopic, ...] = (
    HelpTopic(
        topic_id="getting_started",
        title="Getting Started & Workspace",
        category="Overview",
        summary=(
            "Learn the EstiSketch window layout, reorganized header menus, unified 2D toolbar, "
            "Contextual Action Bar, Command Palette, Properties Dock, and safe file management."
        ),
        keywords=(
            "start", "workspace", "layout", "menu", "toolbar", "flyout", "contextual",
            "action bar", "command palette", "ctrl+k", "layers", "properties", "units",
            "metric", "imperial", "welcome", "tutorial", "addon", "plugin", "save", "esk",
            "autosave",
        ),
        related_tools=("pointer", "panning"),
        sections=(
            HelpSection(
                title="Header Menus, View Switcher & Unified Toolbar",
                body=(
                    "The top header bar uses intent-based menus: File (documents, Import, and "
                    "Export), Tools (Command Palette, Project Summary, Building Units, Layout "
                    "Checks, Wall Cleanup, Local MCP Server, plus Estimating/Pro plugin sections "
                    "when enabled), and the hamburger App Menu (Add-on Manager, Settings, Help, "
                    "Welcome Panel, Video Tutorials, Updates, and About). The center switcher toggles "
                    "2D | Split | 3D views. Below sits a single-row 2D toolbar with direct core "
                    "tools and 5 labeled ▾ flyouts: Structural Elements, Interior & Cabinets, "
                    "Roof Tools, Annotation Tools, and 2D Drafting & Shapes."
                ),
                tips=(
                    "Hover any flyout button to see its sibling tools, or click ▾ to switch.",
                    "Press F1 at any time to open Help focused on the tool you are currently using.",
                ),
            ),
            HelpSection(
                title="Contextual Action Bar, Command Palette & Properties Dock",
                body=(
                    "A floating Contextual Action Bar appears at the top of the 2D canvas whenever "
                    "you draw walls, select objects, or use roof/blueprint tools, surfacing the "
                    "most common actions without cluttering the toolbar. Press Ctrl+K (or open "
                    "Tools > Command Palette...) to search tools, 3D modes, settings, and plugin "
                    "commands. The streamlined Properties Dock includes an inline Name/Layer/Notes "
                    "identity bar, contextual quick actions, a compact pill switcher for mixed "
                    "selections, and smart Building Units visibility."
                ),
                tips=(
                    "Use the status-bar Measurement Units button to switch quickly between "
                    "Imperial (feet & inches) and Metric (m, cm, mm); a live task pill appears "
                    "during background operations.",
                ),
            ),
            HelpSection(
                title="Levels, Layers & Ghosting",
                body=(
                    "Projects are organized into vertical Levels (stories) and Layers. By default, "
                    "only layers belonging to the active level (plus Global layers) are shown. "
                    "Use the Ghost dropdown in the Layers panel to display an onion-skin reference "
                    "of the floor above or below while aligning stairs and exterior walls."
                ),
                tips=(
                    "Locking a layer or individual object protects it from accidental moves or edits.",
                ),
            ),
            HelpSection(
                title="Project Formats, Auto-Save, Add-ons & Tutorials",
                body=(
                    "EstiSketch saves portable .esk project bundles (recommended) as well as "
                    "legacy .xml files. Periodic auto-save snapshots and crash recovery protect "
                    "unsaved work, and rolling backups preserve prior versions on save. Open "
                    "App Menu > Add-on Manager... to install or hot-reload plugins (including "
                    "EstiSketch Pro) with zero restart. Reopen the Welcome Panel or watch the "
                    "YouTube Core Tutorial Series anytime from the App Menu or Starter Tutorials."
                ),
                tips=(
                    "Explore 8 showcase homes under File > Example Projects Gallery...",
                    "Configure auto-save intervals and backup retention in Settings (Ctrl+,).",
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="walls_and_snapping",
        title="Walls, Curves & Precision Snapping",
        category="Core Drafting",
        summary=(
            "Draw straight or curved walls with quarter-inch or metric precision, near-foot/"
            "near-meter snapping, 3-way T-junction miters, and Wall Cleanup & Auto-Heal."
        ),
        keywords=(
            "wall", "curved", "arc", "snap", "flush", "tangent", "miter", "length",
            "split", "merge", "cleanup", "heal", "t-junction", "meter",
        ),
        related_tools=("draw_walls", "add_arc", "add_circle"),
        sections=(
            HelpSection(
                title="Drawing Straight & Curved Walls",
                body=(
                    "Activate Draw Walls (W), click to start a wall chain, and click each corner. "
                    "Press Enter while drawing to type an exact wall length (e.g. 14' 6\" or 3.5 m). "
                    "Press Shift+C mid-segment to turn the active wall into a 3-point curved arc wall, "
                    "and press Esc to finish the chain."
                ),
                tips=(
                    "Near-foot (imperial) / near-meter (metric) snapping automatically nudges "
                    "lengths within tolerance (default 0.5\" / 12.7 mm) to the nearest whole foot "
                    "or meter; customize this behavior in Settings > Snapping & Precision.",
                ),
            ),
            HelpSection(
                title="Snapping, Wall Joins & Auto-Heal Cleanup",
                body=(
                    "EstiSketch prioritizes endpoints, midpoints, arc tangents, wall centerlines, "
                    "face-flush alignment, and wall edges before falling back to angle and grid snaps. "
                    "Both 2D and 3D miters handle 3-way T-junctions and mixed-thickness walls. "
                    "Run Tools > Clean Up & Heal Walls... to remove degenerate stubs, heal near-miss "
                    "corner/T-junction gaps, and merge collinear wall chains while preserving doors "
                    "and windows."
                ),
                tips=(
                    "Use Ctrl+J with two walls selected to join corners cleanly.",
                    "Right-click a wall (or use the Contextual Action Bar) to split/merge walls or "
                    "set independent Left/Right finishes and mitered baseboards.",
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="rooms_and_openings",
        title="Rooms, Floor Openings, Doors & Windows",
        category="Core Drafting",
        summary=(
            "Create rooms automatically or point-by-point, carve floor openings, and place "
            "doors and windows across straight, curved, or split walls."
        ),
        keywords=("room", "floor", "opening", "atrium", "door", "window", "pocket", "pattern", "tile"),
        related_tools=("draw_rooms", "add_floor_opening", "add_doors", "add_windows"),
        sections=(
            HelpSection(
                title="Creating & Styling Rooms",
                body=(
                    "In Draw Rooms mode (R), double-click inside any closed loop of walls to "
                    "auto-generate a room snapped to the interior wall faces, or click individual "
                    "corners and press Esc to finish. Select a room to assign room type, floor "
                    "pattern (wood plank, herringbone, tile, carpet, concrete), rotation, and scale."
                ),
                tips=(
                    "Rooms can also be flagged as Foundation Slabs with thickness and edge type in Properties.",
                ),
            ),
            HelpSection(
                title="Floor Openings, Doors & Windows",
                body=(
                    "Use Add Floor Opening (O) to cut atriums, shafts, or double-height voids out "
                    "of a room's floor/ceiling. Add Doors (D) and Windows (A) by clicking any wall; "
                    "openings can straddle collinear split-wall joints and follow curved walls with "
                    "radial jamb cutouts."
                ),
                tips=(
                    "Pocket doors automatically reserve a 2 x width + 2\" rough cavity on the wall.",
                    "Set default door/window sizes in Settings > Drawing Defaults.",
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="stairs_and_roofs",
        title="Stairs, Structure, Multi-Level & Roof Design",
        category="Architecture",
        summary=(
            "Place 5 stair styles, structural columns/beams/railings, and solve gable, hip, "
            "shed/porch, conical, or custom-pitch roofs."
        ),
        keywords=(
            "stair", "stairs", "winder", "spiral", "column", "post", "beam", "railing",
            "guardrail", "level", "story", "roof", "gable", "hip", "shed", "porch",
            "conical", "cathedral", "eave", "pitch", "ridge",
        ),
        related_tools=(
            "add_stair", "add_column", "add_column_array", "add_beam",
            "add_railing", "design_roof", "draw_roof_polygon",
        ),
        sections=(
            HelpSection(
                title="Stairs & Automatic Floor Cutouts",
                body=(
                    "Select Add Stairs (S), click the stair start point, and move the cursor to set "
                    "direction before clicking to place. In Properties, switch between Straight, "
                    "L-Shaped, U-Shaped, Winder, and Spiral styles and adjust tread count, width, "
                    "and guardrails. Rooms above automatically receive matching floor openings."
                ),
            ),
            HelpSection(
                title="Columns, Beams & Railings",
                body=(
                    "Open the Structural Elements ▾ flyout on the toolbar to place Columns / Posts "
                    "(Shift+P), evenly spaced Column Arrays along room edges (Shift+E), structural "
                    "Beams (Shift+B) with automatic roof-fitting/post trimming, and standalone "
                    "Railings / Guardrails (Shift+G) in 5 styles: baluster, cable, glass, "
                    "horizontal slat, and solid half-wall."
                ),
            ),
            HelpSection(
                title="Roofs, Shed/Porch Tie-Ins & Metric Pitches",
                body=(
                    "Open the Roof Tools ▾ flyout (or press Shift+R for Design Roof), select "
                    "perimeter walls, right-click edges to mark Gable, Eave, or Tie-In, and "
                    "generate gable, hip, half-hip, asymmetric dual-pitch, or L/T/U-shaped roofs. "
                    "Right-click a porch floor (or use the Contextual Action Bar / Properties) to "
                    "generate a single-pitch Shed / Porch roof with automatic house-wall tie-in and "
                    "open porch ceiling. Conical roofs and cathedral pitched ceilings are also "
                    "supported, and pitches display in degrees (°) when metric units are active. "
                    "Draw manual ridge, hip, valley, and eave lines with Add Roof Line (Shift+L)."
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="fixtures_and_kitchens",
        title="Fixtures, PBR Materials, Kitchens & 3D Import",
        category="Interior Design",
        summary=(
            "Browse 147 fixtures across 14 categories, apply 29 PBR materials & 15 floor "
            "patterns, generate kitchens, and import .obj/.glb models or PBR textures."
        ),
        keywords=(
            "fixture", "cabinet", "kitchen", "vanity", "island", "appliance", "furniture",
            "bath", "electrical", "outlet", "switch", "panel", "hvac", "diffuser",
            "thermostat", "mini-split", "pbr", "material", "texture", "obj", "glb", "mtl",
        ),
        related_tools=("add_fixture", "add_kitchen_layout", "draw_cabinet_run"),
        sections=(
            HelpSection(
                title="Fixture Browser (147 Assets Across 14 Categories)",
                body=(
                    "Press F to open the Fixture Browser with Grid/List views, 3D/2D previews, "
                    "Favorites, and Recents. Browse cabinetry, appliances, bath, furniture, "
                    "electrical symbols (outlets, switches, panels, lighting), HVAC registers/"
                    "diffusers/thermostats/mini-splits, decor, and outdoor items. Items auto-snap "
                    "to walls and corners (ceiling/floor registers float freely); press R to "
                    "rotate 90° or drag the rotation handle."
                ),
            ),
            HelpSection(
                title="Kitchen Layouts & Cabinet Runs",
                body=(
                    "From the Interior & Cabinets ▾ flyout, press K for the Kitchen & Bath Vanity "
                    "Layout Generator (9 presets with live preview) or Shift+K (Draw Cabinet Run) "
                    "to drag continuous base/upper cabinet runs with merged countertops and "
                    "backsplashes along any wall."
                ),
            ),
            HelpSection(
                title="29 PBR Materials, 15 Floor Patterns & Custom Imports",
                body=(
                    "EstiSketch ships with 29 built-in PBR presets and 15 procedural 2D/3D floor "
                    "patterns. Import editable multi-material .obj/.mtl or .glb/.gltf models via "
                    "File > Import > 3D Fixture / Model..., or import custom textures, PBR folders, "
                    "and .mtl libraries via File > Import > PBR Material / Texture... Imported "
                    "assets embed cleanly inside portable .esk archives."
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="dimensions_and_blueprints",
        title="Dimensions, Callouts & Blueprint Tracing",
        category="Annotation",
        summary=(
            "Annotate plans with single dimensions, continuous dimension chains, leader callouts, "
            "and calibrated/straightened blueprint image underlays."
        ),
        keywords=("dimension", "chain", "leader", "text", "polyline", "blueprint", "calibrate", "straighten"),
        related_tools=(
            "add_dimension",
            "add_dimension_chain",
            "add_leader",
            "add_text",
            "add_polyline",
            "calibrate_blueprint",
            "straighten_blueprint",
        ),
        sections=(
            HelpSection(
                title="Dimensions, Chains & Leader Callouts",
                body=(
                    "Use Add Dimension (M) for single measurements (double-click a wall or room edge "
                    "to auto-dimension it) or Dimension Chain (Shift+M) for continuous aligned "
                    "strings. Double-click any segment of a finished chain in Select mode to type "
                    "an exact distance. Use Leader Callout (Shift+T) for arrowed construction notes."
                ),
            ),
            HelpSection(
                title="Blueprint Underlay Calibration & Straightening",
                body=(
                    "Import a scanned floor plan via File > Import Blueprint.... Click two known "
                    "reference points and enter the real-world distance to scale the image. If a "
                    "photo is skewed or bowed, use Straighten Blueprint in the Layers panel to drag "
                    "corner and edge handles, then press Enter to apply."
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="viewport_3d_and_blender",
        title="3D Viewport, Ray Tracing & Blender Sync",
        category="3D & Export",
        summary=(
            "Compare the default OpenGL 3.3 viewport, opt-in native CPU preview ray tracing, "
            "Blender Cycles offline rendering, and EstiSketch Pro Render Studio."
        ),
        keywords=(
            "3d", "opengl", "orbit", "walkthrough", "wasd", "paint", "ssao", "dollhouse",
            "framing", "glb", "blender", "cycles", "ray trace", "path tracer", "photo render",
            "render studio", "denoise", "aces", "agx", "reinhard", "estisketch_3d_rt",
        ),
        related_tools=("pointer",),
        sections=(
            HelpSection(
                title="Default Real-Time OpenGL 3.3 Viewport (estisketch_3d_gl)",
                body=(
                    "Switch to Split or 3D in the top header bar for hardware-accelerated live "
                    "drafting and walkthroughs. Orbit mode (O) tumbles and zooms with Dollhouse "
                    "level slicing and Auto-Hide Roofs; Walkthrough mode explores interiors with "
                    "W/A/S/D (plus Q/E vertical). Features Cook-Torrance GGX PBR shading, normal/"
                    "roughness maps, anisotropic filtering, SSAO, compass-synced shadows, interior "
                    "artificial point lights & emissive fixture diffusers, upper-story ceiling "
                    "soffits, 3D framing/post footing overlays, and Textured / Clay / Sketch / "
                    "X-Ray styles inside non-modal HUD popovers (Brush, Camera, Floors, Display, "
                    "Export)."
                ),
            ),
            HelpSection(
                title="Interactive 3D Editing & Paint Brush",
                body=(
                    "In 3D Select mode (V), click to select walls, openings, fixtures, railings, "
                    "or roofs and drag them directly. Use the Paint Brush (B) to apply wall, floor, "
                    "or per-slot fixture materials (Shift+Click paints an entire room; Alt+Click "
                    "samples any surface)."
                ),
            ),
            HelpSection(
                title="Opt-In Native CPU Preview Ray Tracing (estisketch_3d_rt)",
                body=(
                    "Launch File > Export > Render Image (Ray Trace)... (or 3D HUD Export > "
                    "Render Image (Ray Trace)...) to run a zero-dependency, multi-threaded Rust "
                    "CPU path tracer with shared SAH BVH acceleration, multi-bounce GI with window "
                    "light portals, and a Preetham physical sun & sky. Streams progressive 32×32 "
                    "tiles up to 1280×720 (Draft 32 spp / Standard 128 spp) with instant ACES "
                    "Filmic, AgX, or Reinhard tone mapping, a -3.0 to +3.0 EV exposure slider "
                    "(no re-render needed), Cancel support, and PNG/JPEG export."
                ),
            ),
            HelpSection(
                title="Blender 3D Export & Cycles Offline Rendering",
                body=(
                    "For advanced offline rendering (Blender Cycles/Eevee), custom landscaping, "
                    "animation, or studio post-processing, export textured .glb models via File > "
                    "Export > 3D Model (.glb)... or choose File > Export > Open 3D in Blender... "
                    "to launch Blender directly with live Ctrl+S delta sync back into EstiSketch."
                ),
            ),
            HelpSection(
                title="EstiSketch Pro Production Rendering (Render Studio)",
                body=(
                    "When EstiSketch Pro is enabled via the Add-on Manager, Render Image (Ray "
                    "Trace)... upgrades to the non-blocking Render Studio background queue with "
                    "1080p/2K/4K output, Presentation (512 spp) presets, pure-Rust À-Trous AOV "
                    "denoising (Off / Subtle / Balanced / Strong), curated lighting presets synced "
                    "with the 3D Display HUD, saved named 3D camera bookmarks with batch Render All "
                    "Saved Views, and Client Proposal Sheet PDF/SVG export."
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="printing_and_checks",
        title="Printing, Multi-Family, MCP & Layout Checks",
        category="3D & Export",
        summary=(
            "Print PDFs, manage 1–4 unit multi-family plans, run architectural layout checks, "
            "export .sh3d, and connect local MCP automation."
        ),
        keywords=(
            "print", "pdf", "svg", "tiling", "line weight", "summary", "layout check",
            "multi-family", "duplex", "building units", "sh3d", "mcp", "automation",
            "estisketch pro", "proposal",
        ),
        related_tools=("pointer",),
        sections=(
            HelpSection(
                title="Printing, PDF/SVG Export & Pro Plan Sets",
                body=(
                    "EstiSketch Free includes fit-to-page PDF/print output via File > Print / "
                    "Export PDF... (Ctrl+P or Ctrl+E) honoring your active Imperial or Metric "
                    "unit system. With EstiSketch Pro installed, printing upgrades to scaled and "
                    "tiled multi-sheet architectural PDF sets, AIA line-weight presets, custom "
                    "title blocks, and Client Proposal Sheets combining ray-traced renders with "
                    "scaled floor plans."
                ),
            ),
            HelpSection(
                title="Tools: Summary, Multi-Family, Cleanup & Layout Checks",
                body=(
                    "Use Tools > Project Summary... for room area and linear wall totals, "
                    "Tools > Building Units (Multi-Family)... for 1–4 unit duplex/triplex/"
                    "quadplex tagging with mirrored/linked duplication, Tools > Clean Up & Heal "
                    "Walls... to fix drafting gaps, and Tools > Check Architectural Layout... "
                    "(Ctrl+Shift+L) to inspect door swings, clearances, bathroom enclosure, stair "
                    "landings, egress, and drainage. Sweet Home 3D (.sh3d) import/export is under "
                    "File > Import and File > Export."
                ),
            ),
            HelpSection(
                title="Local Model Context Protocol (MCP) Server",
                body=(
                    "Open Tools > Local MCP Server... to configure EstiSketch's zero-dependency, "
                    "local-only MCP server (stdio via `estisketch --mcp` / `python -m "
                    "EstiSketch.mcp`, or opt-in 127.0.0.1 Streamable HTTP) for safe automated "
                    "floor-plan queries and editing."
                ),
            ),
        ),
    ),
)


TOOL_GUIDES: tuple[ToolGuideEntry, ...] = (
    ToolGuideEntry(
        tool_id="pointer",
        name="Select / Edit",
        toolset="Main",
        shortcut="V",
        idle_hint=TOOL_HINTS["pointer"],
        active_hint=TOOL_HINTS["select_object"],
        notes="Press Tab over overlapping items to cycle selection; Ctrl+G / Ctrl+Shift+G groups or ungroups.",
    ),
    ToolGuideEntry(
        tool_id="panning",
        name="Pan View",
        toolset="Main",
        shortcut="P",
        idle_hint=TOOL_HINTS["panning"],
        active_hint=TOOL_HINTS["panning"],
        notes="You can also zoom with the mouse wheel or Ctrl+= / Ctrl+- / Ctrl+0.",
    ),
    ToolGuideEntry(
        tool_id="draw_walls",
        name="Draw Walls",
        toolset="Main",
        shortcut="W",
        idle_hint=TOOL_HINTS["draw_walls"],
        active_hint=TOOL_HINTS["draw_walls_active"],
        notes="Press Enter for exact length input or Shift+C mid-wall to bend into a curved arc wall.",
    ),
    ToolGuideEntry(
        tool_id="draw_rooms",
        name="Draw Rooms",
        toolset="Main",
        shortcut="R",
        idle_hint=TOOL_HINTS["draw_rooms"],
        active_hint=TOOL_HINTS["draw_rooms_active"],
        notes="Double-click inside any closed wall perimeter before placing points to auto-create a room.",
    ),
    ToolGuideEntry(
        tool_id="add_floor_opening",
        name="Add Floor Opening",
        toolset="Main",
        shortcut="O",
        idle_hint=TOOL_HINTS["add_floor_opening"],
        active_hint=TOOL_HINTS["add_floor_opening_active"],
        notes="Creates atriums, lightwells, shafts, or double-height voids that deduct from room areas.",
    ),
    ToolGuideEntry(
        tool_id="add_doors",
        name="Add Doors",
        toolset="Main",
        shortcut="D",
        idle_hint=TOOL_HINTS["add_doors"],
        active_hint="Move along wall to position door | Click to place",
        notes="Supports single, double, sliding, pocket, bi-fold, frame, and garage doors.",
    ),
    ToolGuideEntry(
        tool_id="add_windows",
        name="Add Windows",
        toolset="Main",
        shortcut="A",
        idle_hint=TOOL_HINTS["add_windows"],
        active_hint="Move along wall to position window | Click to place",
        notes="Supports sliding, fixed, and double-hung windows across straight or curved walls.",
    ),
    ToolGuideEntry(
        tool_id="add_stair",
        name="Add Stairs",
        toolset="Main",
        shortcut="S",
        idle_hint=TOOL_HINTS["add_stair"],
        active_hint=TOOL_HINTS["add_stair_active"],
        notes="Configure Straight, L-Shaped, U-Shaped, Winder, or Spiral geometry in Properties.",
    ),
    ToolGuideEntry(
        tool_id="add_column",
        name="Column / Post",
        toolset="Structural Elements",
        shortcut="Shift+P",
        idle_hint=TOOL_HINTS["add_column"],
        active_hint=TOOL_HINTS["select_column"],
        notes="Select 2 columns and a door to center symmetrically via right-click or Action Bar.",
    ),
    ToolGuideEntry(
        tool_id="add_column_array",
        name="Columns Along Edge",
        toolset="Structural Elements",
        shortcut="Shift+E",
        idle_hint=TOOL_HINTS["add_column_array"],
        active_hint=TOOL_HINTS["add_column_array"],
        notes="Click a room or porch edge to distribute evenly spaced structural columns.",
    ),
    ToolGuideEntry(
        tool_id="add_beam",
        name="Draw Beam",
        toolset="Structural Elements",
        shortcut="Shift+B",
        idle_hint=TOOL_HINTS["add_beam"],
        active_hint=TOOL_HINTS["select_beam"],
        notes="Snaps to columns and walls with automatic roof-fitting and post trimming.",
    ),
    ToolGuideEntry(
        tool_id="add_railing",
        name="Draw Railing / Guardrail",
        toolset="Structural Elements",
        shortcut="Shift+G",
        idle_hint=TOOL_HINTS["add_railing"],
        active_hint=TOOL_HINTS["select_railing"],
        notes="Supports baluster, cable, glass, horizontal slat, and solid half-wall styles.",
    ),
    ToolGuideEntry(
        tool_id="add_fixture",
        name="Fixture Browser",
        toolset="Interior Design",
        shortcut="F",
        idle_hint=TOOL_HINTS["add_fixture"],
        active_hint=TOOL_HINTS["select_fixture"],
        notes="Press F again while active to reopen the Fixture Browser dialog.",
    ),
    ToolGuideEntry(
        tool_id="add_kitchen_layout",
        name="Kitchen & Bath Layout",
        toolset="Interior Design",
        shortcut="K",
        idle_hint=TOOL_HINTS["add_kitchen_layout"],
        active_hint=TOOL_HINTS["add_kitchen_layout"],
        notes="Places complete multi-cabinet presets (L, U, Galley, Island, Peninsula, Vanities).",
    ),
    ToolGuideEntry(
        tool_id="draw_cabinet_run",
        name="Draw Cabinet Run",
        toolset="Interior Design",
        shortcut="Shift+K",
        idle_hint=TOOL_HINTS["draw_cabinet_run"],
        active_hint=TOOL_HINTS["draw_cabinet_run_active"],
        notes="Generates continuous base/upper cabinet runs with merged countertops along any wall.",
    ),
    ToolGuideEntry(
        tool_id="add_polyline",
        name="Add Polyline",
        toolset="Annotation",
        shortcut="L",
        idle_hint=TOOL_HINTS["add_polyline"],
        active_hint=TOOL_HINTS["add_polyline_active"],
        notes="Great for reference lines, site setbacks, or dashed overhead beams.",
    ),
    ToolGuideEntry(
        tool_id="add_dimension",
        name="Add Dimension",
        toolset="Main",
        shortcut="M",
        idle_hint=TOOL_HINTS["add_dimension"],
        active_hint=TOOL_HINTS["add_dimension_active"],
        notes="Double-click a wall or room edge while active to generate a quick dimension line.",
    ),
    ToolGuideEntry(
        tool_id="add_dimension_chain",
        name="Dimension Chain",
        toolset="Main",
        shortcut="Shift+M",
        idle_hint=TOOL_HINTS["add_dimension_chain"],
        active_hint=TOOL_HINTS["add_dimension_chain_points"],
        notes="Double-click any segment of a finished chain in Select mode to type an exact length.",
    ),
    ToolGuideEntry(
        tool_id="add_leader",
        name="Leader Callout",
        toolset="Main",
        shortcut="Shift+T",
        idle_hint=TOOL_HINTS["add_leader"],
        active_hint=TOOL_HINTS["add_leader_shoulder"],
        notes="Arrowhead snaps to walls, openings, and stairs for crisp construction callouts.",
    ),
    ToolGuideEntry(
        tool_id="add_text",
        name="Add Text",
        toolset="Main",
        shortcut="T",
        idle_hint=TOOL_HINTS["add_text"],
        active_hint="Click on canvas to place text annotation",
        notes="Edit text string, font size, and color in the Properties dock.",
    ),
    ToolGuideEntry(
        tool_id="add_circle",
        name="Add Circle",
        toolset="Annotation",
        shortcut="C",
        idle_hint=TOOL_HINTS["add_circle"],
        active_hint=TOOL_HINTS["add_circle_active"],
        notes="Draws drafting reference circles for columns, turning radii, or arcs.",
    ),
    ToolGuideEntry(
        tool_id="add_arc",
        name="Add Arc",
        toolset="Annotation",
        shortcut="Shift+A",
        idle_hint=TOOL_HINTS["add_arc"],
        active_hint=TOOL_HINTS["add_arc_active_end"],
        notes="Click start, midpoint bulge, and end point to draw a 3-point drafting arc.",
    ),
    ToolGuideEntry(
        tool_id="design_roof",
        name="Design Roof",
        toolset="Roof",
        shortcut="Shift+R",
        idle_hint=TOOL_HINTS["design_roof"],
        active_hint=TOOL_HINTS["design_roof"],
        notes="Right-click selected perimeter walls to toggle Gable vs. Eave before generating.",
    ),
    ToolGuideEntry(
        tool_id="draw_roof_polygon",
        name="Draw Roof Polygon",
        toolset="Roof",
        shortcut="Shift+L",
        idle_hint=TOOL_HINTS["draw_roof_polygon"],
        active_hint=TOOL_HINTS["draw_roof_polygon_active"],
        notes=(
            "Trace the bearing/plate line (or toggle Rectangle mode) to create a roof over "
            "partial walls, open porches, or freestanding structures. Click any edge after "
            "placement to switch between Eave, Gable, and Tie-In."
        ),
    ),
    ToolGuideEntry(
        tool_id="calibrate_blueprint",
        name="Calibrate Blueprint",
        toolset="Blueprint",
        shortcut="Layers Panel",
        idle_hint=TOOL_HINTS["calibrate_blueprint"],
        active_hint=TOOL_HINTS["calibrate_blueprint"],
        notes="Started from File > Import Blueprint... or the Blueprint controls in Layers.",
    ),
    ToolGuideEntry(
        tool_id="straighten_blueprint",
        name="Straighten Blueprint",
        toolset="Blueprint",
        shortcut="Layers Panel",
        idle_hint=TOOL_HINTS["straighten_blueprint"],
        active_hint=TOOL_HINTS["straighten_blueprint"],
        notes="Drag corner handles to fix perspective skew and edge handles to remove paper bow.",
    ),
    ToolGuideEntry(
        tool_id="move_blueprint",
        name="Move Blueprint",
        toolset="Blueprint",
        shortcut="Layers Panel",
        idle_hint=TOOL_HINTS["move_blueprint"],
        active_hint=TOOL_HINTS["move_blueprint"],
        notes="Repositions the calibrated underlay image relative to your plan.",
    ),
)


KEYBOARD_SHORTCUTS: tuple[ShortcutEntry, ...] = (
    # Drawing Tools
    ShortcutEntry("V", "Select / Pointer tool", "Drawing Tools", "2D & 3D"),
    ShortcutEntry("P", "Panning tool", "Drawing Tools", "2D"),
    ShortcutEntry("W", "Draw Walls tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+C", "Toggle curved arc mode while drawing a wall", "Drawing Tools", "2D"),
    ShortcutEntry("Enter", "Enter exact wall length (while drawing walls) or finish chain/leader", "Drawing Tools", "2D"),
    ShortcutEntry("R", "Draw Rooms tool (or rotate fixture 90° / flip cabinet side)", "Drawing Tools", "2D"),
    ShortcutEntry("O", "Add Floor Opening tool", "Drawing Tools", "2D"),
    ShortcutEntry("D", "Add Doors tool", "Drawing Tools", "2D"),
    ShortcutEntry("A", "Add Windows tool", "Drawing Tools", "2D"),
    ShortcutEntry("S", "Add Stairs tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+P", "Place Column / Post tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+E", "Place Columns Along Room Edge tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+B", "Draw Beam tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+G", "Draw Railing / Guardrail tool", "Drawing Tools", "2D"),
    ShortcutEntry("F", "Place Fixture / open Fixture Browser", "Drawing Tools", "2D"),
    ShortcutEntry("K", "Kitchen & Bath Layout Generator", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+K", "Draw Cabinet Run tool", "Drawing Tools", "2D"),
    ShortcutEntry("M", "Add Dimension tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+M", "Add Dimension Chain tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+T", "Add Leader Callout tool", "Drawing Tools", "2D"),
    ShortcutEntry("T", "Add Text annotation tool", "Drawing Tools", "2D"),
    ShortcutEntry("L", "Add Polyline tool", "Drawing Tools", "2D"),
    ShortcutEntry("C", "Add Circle tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+A", "Add Arc tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+R", "Design Roof tool", "Drawing Tools", "2D"),
    ShortcutEntry("Shift+L", "Add Roof Line tool", "Drawing Tools", "2D"),
    ShortcutEntry("Esc", "Finish wall/room/opening or cancel active preview", "Drawing Tools", "2D"),
    # Editing & Selection
    ShortcutEntry("Ctrl+Z", "Undo", "Editing & Selection", "2D"),
    ShortcutEntry("Ctrl+Y", "Redo", "Editing & Selection", "2D"),
    ShortcutEntry("Ctrl+C / Ctrl+X / Ctrl+V", "Copy / Cut / Paste selected objects", "Editing & Selection", "2D"),
    ShortcutEntry("Ctrl+A", "Select all visible unlocked objects", "Editing & Selection", "2D"),
    ShortcutEntry("Ctrl+G / Ctrl+Shift+G", "Group / Ungroup selected objects", "Editing & Selection", "2D"),
    ShortcutEntry("Ctrl+J", "Join selected walls", "Editing & Selection", "2D"),
    ShortcutEntry("Tab", "Cycle selection among overlapping objects under cursor", "Editing & Selection", "2D"),
    ShortcutEntry("Delete / Backspace", "Delete selected objects", "Editing & Selection", "2D"),
    # View & Navigation
    ShortcutEntry("Ctrl+= / Ctrl+- / Ctrl+0", "Zoom In / Zoom Out / Reset Zoom", "View & Navigation", "2D"),
    ShortcutEntry("Ctrl+K", "Open Command Palette", "View & Navigation", "2D & 3D"),
    ShortcutEntry("F1", "Open EstiSketch Help Center", "View & Navigation", "2D & 3D"),
    ShortcutEntry("Ctrl+,", "Open Settings", "View & Navigation", "2D"),
    # File & Project
    ShortcutEntry("Ctrl+N", "New project", "File & Project", "2D"),
    ShortcutEntry("Ctrl+Shift+N", "Generate Floor Plan wizard", "File & Project", "2D"),
    ShortcutEntry("Ctrl+O", "Open project (.esk / .xml)", "File & Project", "2D"),
    ShortcutEntry("Ctrl+S / Ctrl+Shift+S", "Save / Save As", "File & Project", "2D"),
    ShortcutEntry("Ctrl+P / Ctrl+E", "Print / Export PDF & SVG", "File & Project", "2D"),
    ShortcutEntry("Ctrl+Shift+L", "Check Architectural Layout", "File & Project", "2D"),
    # 3D Viewport
    ShortcutEntry("V / O / B", "3D Select / Orbit / Paint Material Brush mode", "3D Viewport", "3D"),
    ShortcutEntry("W A S D / Arrows", "Walkthrough move forward, left, back, right", "3D Viewport", "3D"),
    ShortcutEntry("Q / E", "Walkthrough move down / up", "3D Viewport", "3D"),
    ShortcutEntry("R / Alt+Drag", "Rotate selected fixture in 3D (hold Shift for 1° steps)", "3D Viewport", "3D"),
    ShortcutEntry("Shift+Click (Brush)", "Paint all interior walls of a room at once", "3D Viewport", "3D"),
    ShortcutEntry("Alt+Click (Brush)", "Eyedropper: sample surface finish & color", "3D Viewport", "3D"),
)


STARTER_TUTORIALS: tuple[StarterTutorial, ...] = (
    StarterTutorial(
        tutorial_id="first_floor_plan",
        title="Tutorial 1: Draft Your First Room & Floor Plan",
        duration="~3 min",
        summary="Draw a closed exterior shell, auto-create a room, insert doors/windows, and inspect it in 3D.",
        recommended_sample_id="demo_houses/2 Bed 1.5 Bath 1200 sq ft",
        steps=(
            TutorialStep(
                step_number=1,
                title="Draw the exterior wall loop",
                instruction=(
                    "Press W for Draw Walls. Click your first corner, move right, and press "
                    "Enter to type 30' 0\". Continue down 24' 0\", left 30' 0\", and click back "
                    "on the start point to close the rectangle, then press Esc."
                ),
                tip="Watch the cyan face-flush and alignment guides to keep corners square.",
            ),
            TutorialStep(
                step_number=2,
                title="Generate the room automatically",
                instruction=(
                    "Press R for Draw Rooms and double-click anywhere inside the closed walls. "
                    "EstiSketch traces the interior wall faces and creates a Room automatically."
                ),
                tip="Select the room to set a room name, floor pattern, and ceiling height.",
            ),
            TutorialStep(
                step_number=3,
                title="Place doors, windows, and dimensions",
                instruction=(
                    "Press D to click a wall and place an entry door, then press A to add windows. "
                    "Press M and double-click any exterior wall to add an automatic dimension line."
                ),
            ),
            TutorialStep(
                step_number=4,
                title="Preview in Split or 3D view",
                instruction=(
                    "Click Split or 3D in the top header bar. Drag to orbit around your plan, or "
                    "switch to Walkthrough mode and explore with WASD."
                ),
            ),
        ),
    ),
    StarterTutorial(
        tutorial_id="kitchen_and_3d_paint",
        title="Tutorial 2: Kitchen Layout, Fixtures & 3D Paint Brush",
        duration="~3 min",
        summary="Drop a parametric kitchen layout, add fixtures, and paint room surfaces live in 3D.",
        recommended_sample_id="demo_houses/simple_two_story_colonial",
        steps=(
            TutorialStep(
                step_number=1,
                title="Insert a kitchen preset",
                instruction=(
                    "Open the Interior & Cabinets ▾ flyout on the toolbar (or press K). Choose an "
                    "L-Shaped or U-Shaped preset, press R to rotate if needed, and click near a "
                    "kitchen corner to snap it flush against the walls."
                ),
            ),
            TutorialStep(
                step_number=2,
                title="Add custom cabinet runs or appliances",
                instruction=(
                    "Press F to open the Fixture Browser for individual refrigerators, sinks, "
                    "or furniture, or press Shift+K (Draw Cabinet Run) to drag a continuous "
                    "countertop run along any wall."
                ),
                tip="While drawing a cabinet run, press R to flip which side the doors face.",
            ),
            TutorialStep(
                step_number=3,
                title="Paint finishes directly in 3D",
                instruction=(
                    "Open 3D view, press B for the Paint Material Brush, pick a wall finish and "
                    "color from the brush popover, and Shift+Click any wall to paint the entire room."
                ),
            ),
        ),
    ),
    StarterTutorial(
        tutorial_id="blueprint_multistory_roof",
        title="Tutorial 3: Multi-Story Stairs, Blueprints & Roof Design",
        duration="~4 min",
        summary="Trace a scanned plan, connect two stories with stairs, and generate an asymmetric roof.",
        recommended_sample_id="demo_houses/2 Story 3 Bed 2 Bath with Garage",
        steps=(
            TutorialStep(
                step_number=1,
                title="Trace an existing plan (optional)",
                instruction=(
                    "Choose File > Import Blueprint..., click two endpoints of a known wall on "
                    "the image, and enter its real distance to calibrate the underlay to 1:1 scale."
                ),
            ),
            TutorialStep(
                step_number=2,
                title="Add Level 2 & connect with stairs",
                instruction=(
                    "In the Layers panel, add Level 2 and enable Ghost > Below (N-1) so Level 1 "
                    "shows faintly underneath. Press S on Level 1 to place a staircase; EstiSketch "
                    "cuts matching stair openings in upper rooms automatically."
                ),
            ),
            TutorialStep(
                step_number=3,
                title="Design & customize the roof",
                instruction=(
                    "Open the Roof Tools ▾ flyout (or press Shift+R), select the exterior "
                    "perimeter walls, right-click gable walls to mark them as Gable, and click "
                    "Generate. Adjust individual edge pitches in Properties to shift the ridge."
                ),
            ),
        ),
    ),
)


_TOOL_TO_TOPIC: dict[str, str] = {
    "pointer": "getting_started",
    "panning": "getting_started",
    "draw_walls": "walls_and_snapping",
    "add_circle": "walls_and_snapping",
    "add_arc": "walls_and_snapping",
    "draw_rooms": "rooms_and_openings",
    "add_floor_opening": "rooms_and_openings",
    "add_doors": "rooms_and_openings",
    "add_windows": "rooms_and_openings",
    "add_stair": "stairs_and_roofs",
    "add_column": "stairs_and_roofs",
    "add_column_array": "stairs_and_roofs",
    "add_beam": "stairs_and_roofs",
    "add_railing": "stairs_and_roofs",
    "design_roof": "stairs_and_roofs",
    "draw_roof_polygon": "stairs_and_roofs",
    "add_fixture": "fixtures_and_kitchens",
    "add_kitchen_layout": "fixtures_and_kitchens",
    "draw_cabinet_run": "fixtures_and_kitchens",
    "add_polyline": "dimensions_and_blueprints",
    "add_dimension": "dimensions_and_blueprints",
    "add_dimension_chain": "dimensions_and_blueprints",
    "add_leader": "dimensions_and_blueprints",
    "add_text": "dimensions_and_blueprints",
    "calibrate_blueprint": "dimensions_and_blueprints",
    "straighten_blueprint": "dimensions_and_blueprints",
    "move_blueprint": "dimensions_and_blueprints",
}


def get_topic_by_id(topic_id: str) -> HelpTopic | None:
    """Return the ``HelpTopic`` matching ``topic_id``, or ``None``."""
    for topic in HELP_TOPICS:
        if topic.topic_id == topic_id:
            return topic
    return None


def get_tool_guide(tool_id: str | None) -> ToolGuideEntry | None:
    """Return the ``ToolGuideEntry`` matching ``tool_id``, or ``None``."""
    if not tool_id:
        return None
    for guide in TOOL_GUIDES:
        if guide.tool_id == tool_id:
            return guide
    return None


def resolve_topic_for_tool(tool_mode: str | None) -> str:
    """Return the best ``topic_id`` for an active canvas ``tool_mode``."""
    if not tool_mode:
        return "getting_started"
    return _TOOL_TO_TOPIC.get(tool_mode, "getting_started")


def _score_tokens(tokens: list[str], primary_text: str, secondary_text: str) -> int:
    """Compute a simple relevance score requiring all query tokens to match."""
    primary_low = primary_text.lower()
    secondary_low = secondary_text.lower()
    combined = f"{primary_low} {secondary_low}"
    if not all(tok in combined for tok in tokens):
        return 0
    score = 0
    for tok in tokens:
        if tok in primary_low:
            score += 10
            if primary_low.startswith(tok):
                score += 4
        if tok in secondary_low:
            score += 3
    return score


def search_help(query: str) -> list[SearchResult]:
    """Search topics, tools, shortcuts, and tutorials using case-insensitive tokens."""
    tokens = [tok.strip().lower() for tok in (query or "").split() if tok.strip()]
    if not tokens:
        return []

    results: list[SearchResult] = []

    for topic in HELP_TOPICS:
        sec_text = " ".join(
            f"{sec.title} {sec.body} {' '.join(sec.tips)}" for sec in topic.sections
        )
        secondary = f"{topic.category} {topic.summary} {' '.join(topic.keywords)} {sec_text}"
        score = _score_tokens(tokens, topic.title, secondary)
        if score > 0:
            results.append(
                SearchResult(
                    kind="topic",
                    target_id=topic.topic_id,
                    title=topic.title,
                    subtitle=topic.summary,
                    category=topic.category,
                    score=score,
                )
            )

    for guide in TOOL_GUIDES:
        secondary = (
            f"{guide.tool_id} {guide.toolset} {guide.shortcut} "
            f"{guide.idle_hint} {guide.active_hint} {guide.notes}"
        )
        score = _score_tokens(tokens, guide.name, secondary)
        if score > 0:
            results.append(
                SearchResult(
                    kind="tool",
                    target_id=guide.tool_id,
                    title=f"{guide.name} ({guide.shortcut})",
                    subtitle=guide.idle_hint,
                    category=f"Tool • {guide.toolset}",
                    score=score,
                )
            )

    for shortcut in KEYBOARD_SHORTCUTS:
        primary = f"{shortcut.keys} {shortcut.action}"
        secondary = f"{shortcut.category} {shortcut.context}"
        score = _score_tokens(tokens, primary, secondary)
        if score > 0:
            results.append(
                SearchResult(
                    kind="shortcut",
                    target_id=shortcut.keys,
                    title=f"{shortcut.keys} — {shortcut.action}",
                    subtitle=f"{shortcut.category} ({shortcut.context})",
                    category="Keyboard Shortcut",
                    score=score,
                )
            )

    for tutorial in STARTER_TUTORIALS:
        step_text = " ".join(
            f"{st.title} {st.instruction} {st.tip}" for st in tutorial.steps
        )
        secondary = f"{tutorial.summary} {step_text}"
        score = _score_tokens(tokens, tutorial.title, secondary)
        if score > 0:
            results.append(
                SearchResult(
                    kind="tutorial",
                    target_id=tutorial.tutorial_id,
                    title=tutorial.title,
                    subtitle=tutorial.summary,
                    category=f"Tutorial • {tutorial.duration}",
                    score=score,
                )
            )

    results.sort(key=lambda r: (-r.score, r.title.lower()))
    return results
