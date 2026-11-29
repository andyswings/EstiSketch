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
            "Learn the EstiSketch window layout, 2D | Split | 3D switcher, "
            "toolsets, Layers & Properties dock, and safe file management."
        ),
        keywords=("start", "workspace", "layout", "layers", "properties", "save", "esk", "autosave"),
        related_tools=("pointer", "panning"),
        sections=(
            HelpSection(
                title="Main Workspace",
                body=(
                    "The top bar provides the File menu on the left and the 2D | Split | 3D "
                    "view switcher in the center. Directly below sits the drawing toolbar "
                    "with a Toolset selector (Main, Annotation, Roof, Interior Design) so only "
                    "relevant tools clutter the bar."
                ),
                tips=(
                    "Use the right-hand Layers & Properties dock to inspect or edit any selected object.",
                    "Press F1 at any time to open Help focused on the tool you are currently using.",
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
                title="Project Formats, Auto-Save & Backups",
                body=(
                    "EstiSketch saves portable .esk project bundles (recommended) as well as "
                    "legacy .xml files. Periodic auto-save snapshots protect unsaved edits against "
                    "unexpected crashes, and rolling backups preserve prior versions whenever you "
                    "overwrite an existing file."
                ),
                tips=(
                    "Explore built-in homes and bathroom layouts under File > Sample Projects.",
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
            "Draw straight or curved walls with quarter-inch precision, near-foot snapping, "
            "face-flush alignment, and tangent snapping."
        ),
        keywords=("wall", "curved", "arc", "snap", "flush", "tangent", "miter", "length", "split", "merge"),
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
                    "Near-foot snapping automatically nudges lengths within tolerance (default 0.5\") "
                    "to the nearest whole foot; customize this behavior in Settings > Snapping & Precision.",
                ),
            ),
            HelpSection(
                title="Snapping & Wall Joins",
                body=(
                    "EstiSketch prioritizes endpoints, midpoints, arc tangents, wall centerlines, "
                    "face-flush alignment, and wall edges before falling back to angle and grid snaps. "
                    "Cyan guides indicate face-flush or tangent alignment."
                ),
                tips=(
                    "Use Ctrl+J with two walls selected to join corners cleanly.",
                    "Right-click a wall for split/merge actions or set independent Left/Right finishes and baseboards.",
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
        title="Stairs, Multi-Level & Roof Design",
        category="Architecture",
        summary=(
            "Place straight, L-shaped, U-shaped, or spiral stairs with automatic floor cutouts "
            "and solve gable, hip, or custom-pitch roofs."
        ),
        keywords=("stair", "stairs", "level", "story", "roof", "gable", "hip", "eave", "pitch", "ridge"),
        related_tools=("add_stair", "design_roof", "add_roof_line"),
        sections=(
            HelpSection(
                title="Stairs & Automatic Floor Cutouts",
                body=(
                    "Select Add Stairs (S), click the stair start point, and move the cursor to set "
                    "direction before clicking to place. In Properties, switch between Straight, "
                    "L-Shaped, U-Shaped, and Spiral styles and adjust tread count, width, and railings. "
                    "Rooms above automatically receive matching floor openings."
                ),
            ),
            HelpSection(
                title="Roofs & Asymmetric Pitches",
                body=(
                    "Switch to the Roof toolset (or press Shift+R for Design Roof), select perimeter "
                    "walls, right-click edges to mark Gable vs. Eave, and generate the roof. You can "
                    "adjust per-edge pitches to shift ridges asymmetrically or draw manual ridge, "
                    "hip, valley, and eave lines with Add Roof Line (Shift+L)."
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="fixtures_and_kitchens",
        title="Cabinets, Kitchens & Fixtures",
        category="Interior Design",
        summary=(
            "Browse 46+ cabinets, appliances, bath, and living fixtures, generate full kitchen "
            "layouts, or draw custom cabinet runs."
        ),
        keywords=("fixture", "cabinet", "kitchen", "vanity", "island", "appliance", "furniture", "bath"),
        related_tools=("add_fixture", "add_kitchen_layout", "draw_cabinet_run"),
        sections=(
            HelpSection(
                title="Placing Fixtures & Furniture",
                body=(
                    "Press F to open the Fixture Browser and place individual cabinets, vanities, "
                    "plumbing fixtures, appliances, HVAC units, or furniture. Placed items auto-snap "
                    "flush to walls and corners; press R while placing to rotate in 90-degree steps "
                    "or drag the rotation handle on selected fixtures."
                ),
            ),
            HelpSection(
                title="Kitchen Layouts & Cabinet Runs",
                body=(
                    "Press K for the Kitchen & Bath Vanity Layout Generator (L-shape, U-shape, Galley, "
                    "Peninsula, Island, and vanity presets). Use Draw Cabinet Run (Shift+K) to click "
                    "start and end points along a wall and generate merged base/upper runs with "
                    "continuous countertops and backsplashes."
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
        title="3D Viewport, Editing & Blender Live Sync",
        category="3D & Export",
        summary=(
            "Navigate in Orbit or Walkthrough mode, paint materials directly in 3D, export .glb, "
            "and sync live edits with Blender."
        ),
        keywords=("3d", "orbit", "walkthrough", "wasd", "paint", "ssao", "dollhouse", "glb", "blender"),
        related_tools=("pointer",),
        sections=(
            HelpSection(
                title="3D Navigation & Visual Styles",
                body=(
                    "Switch to Split or 3D in the top header bar. Orbit mode (O) lets you drag to "
                    "tumble, scroll to zoom, and use Dollhouse level slicing or Auto-Hide Roofs. "
                    "Walkthrough mode lets you move inside rooms using W/A/S/D (plus Q/E vertical) "
                    "and drag to look around. Switch between Textured, Clay, Sketch, and X-Ray styles."
                ),
            ),
            HelpSection(
                title="Interactive 3D Editing & Blender Live Sync",
                body=(
                    "In 3D Select mode (V), click to select walls, openings, fixtures, or roofs and "
                    "drag them directly. Use the Paint Brush (B) to apply wall/floor materials "
                    "(Shift+Click paints an entire room; Alt+Click samples). Use File > Open 3D in "
                    "Blender... to launch Blender; every Ctrl+S save in Blender syncs changes back "
                    "into EstiSketch automatically."
                ),
            ),
        ),
    ),
    HelpTopic(
        topic_id="printing_and_takeoffs",
        title="Printing, PDF/SVG Export & Takeoffs",
        category="3D & Export",
        summary=(
            "Print scaled or tiled plan sets to physical printers, PDF, or SVG, run architectural "
            "layout checks, and generate material estimates."
        ),
        keywords=("print", "pdf", "svg", "tiling", "line weight", "takeoff", "materials", "layout check"),
        related_tools=("pointer",),
        sections=(
            HelpSection(
                title="Printing, Tiling & Vector Export",
                body=(
                    "Open File > Print / Export (PDF / SVG)... (Ctrl+P or Ctrl+E) to choose paper "
                    "size (Letter through Arch E), architectural or metric scale, multi-page tiling "
                    "with registration marks, AIA line-weight presets, and an editable title block."
                ),
            ),
            HelpSection(
                title="Layout Checks & Material Takeoffs",
                body=(
                    "Run File > Check Architectural Layout... (Ctrl+Shift+L) to inspect door swing, "
                    "fixture, bathroom, kitchen walkway, stair landing, and primary-suite access rules. "
                    "Use Manage Materials (Ctrl+M) and Estimate Materials (Ctrl+Shift+M) to configure "
                    "framing/waste assumptions and review calculated quantities."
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
        notes="Configure Straight, L-Shaped, U-Shaped, or Spiral geometry in Properties after placement.",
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
        tool_id="add_roof_line",
        name="Draw Roof Line",
        toolset="Roof",
        shortcut="Shift+L",
        idle_hint=TOOL_HINTS["add_roof_line"],
        active_hint=TOOL_HINTS["add_roof_line_active"],
        notes="Draw manual ridge, hip, valley, or eave lines and adjust pitch in Properties.",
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
    ShortcutEntry("F1", "Open EstiSketch Help Center", "View & Navigation", "2D & 3D"),
    ShortcutEntry("Ctrl+,", "Open Settings", "View & Navigation", "2D"),
    # File & Project
    ShortcutEntry("Ctrl+N", "New project", "File & Project", "2D"),
    ShortcutEntry("Ctrl+Shift+N", "Generate Floor Plan wizard", "File & Project", "2D"),
    ShortcutEntry("Ctrl+O", "Open project (.esk / .xml)", "File & Project", "2D"),
    ShortcutEntry("Ctrl+S / Ctrl+Shift+S", "Save / Save As", "File & Project", "2D"),
    ShortcutEntry("Ctrl+P / Ctrl+E", "Print / Export PDF & SVG", "File & Project", "2D"),
    ShortcutEntry("Ctrl+M", "Manage Materials & takeoff assumptions", "File & Project", "2D"),
    ShortcutEntry("Ctrl+Shift+M", "Estimate Materials (Takeoff)", "File & Project", "2D"),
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
        recommended_sample_id="demo_houses/house1_gable_2bed_1_5bath_1200sqft",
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
        recommended_sample_id="demo_houses/house3_l_shape_2bed_2bath_office_1500sqft",
        steps=(
            TutorialStep(
                step_number=1,
                title="Insert a kitchen preset",
                instruction=(
                    "Switch the toolbar dropdown to Interior Design (or press K). Choose an "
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
        recommended_sample_id="demo_houses/house2_two_story_3bed_2bath_garage_1800sqft",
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
                    "Switch to the Roof toolset (Shift+R), select the exterior perimeter walls, "
                    "right-click gable walls to mark them as Gable, and click Generate. Adjust "
                    "individual edge pitches in Properties to shift the ridge."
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
    "design_roof": "stairs_and_roofs",
    "add_roof_line": "stairs_and_roofs",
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
