"""Headless canvas and MCP session state for non-GUI EstiSketch execution.

This module intentionally avoids importing ``gi``, ``Gtk``, ``cairo``, or
``bpy`` so the MCP server can load, edit, query, undo/redo, and save
``.esk``/``.xml`` projects completely headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from EstiSketch.Canvas.canvas_state import CanvasStateMixin
from EstiSketch.Canvas.events_helpers import EventsHelpersMixin
from EstiSketch.Canvas.events_roof import CanvasRoofEventsMixin
from EstiSketch.Canvas.project_reset import (
    CONTENT_LIST_ATTRS,
    TRANSIENT_FALSE_ATTRS,
    TRANSIENT_NONE_ATTRS,
    reset_canvas_content,
)
from EstiSketch.Canvas.utils import generate_identifier
from EstiSketch.components import (
    Arc,
    Circle,
    Column,
    ColumnConstraint,
    Dimension,
    DimensionChain,
    Fixture,
    FloorOpening,
    Layer,
    LeaderCallout,
    Level,
    Room,
    Text,
    Wall,
)
from EstiSketch.config import load_config
from EstiSketch.measurement_utils import get_unit_system, set_unit_system
from EstiSketch.models.building_units import BuildingUnit
from EstiSketch.project_io import open_project, save_project
from EstiSketch.roof_components import Roof, RoofEdge


class HeadlessCanvas(CanvasStateMixin, CanvasRoofEventsMixin, EventsHelpersMixin):
    """Minimal pure-Python canvas model compatible with ``project_io`` and tools."""

    def __init__(self, config: dict[str, object] | None = None) -> None:
        """Initialize a clean single-level, single-layer headless canvas."""
        self.config: dict[str, object] = dict(config) if config is not None else load_config()
        unit_system = str(self.config.get("UNIT_SYSTEM", get_unit_system()))
        try:
            set_unit_system(unit_system)
        except ValueError:
            set_unit_system("feet_inches")

        default_level_id = generate_identifier("level")
        default_layer_id = generate_identifier("layer")

        self.levels: list[Level] = [
            Level(id=default_level_id, name="Level 1", elevation=0.0)
        ]
        self.active_level_id: str = default_level_id
        self.show_all_levels: bool = False
        self.ghost_level_id: str | None = None
        self.ghost_opacity: float = 0.25
        self._rendering_ghost_level: str | None = None
        self.cut_lower_ceiling_under_stairs: bool = False
        self.north_angle: float = 0.0

        self.building_units: list[BuildingUnit] = []
        self.show_unit_overlay: bool = False

        self.layers: list[Layer] = [
            Layer(
                id=default_layer_id,
                name="Layer 0",
                visible=True,
                locked=False,
                opacity=1.0,
                level_id=default_level_id,
            )
        ]
        self.active_layer_id: str = default_layer_id

        # Model component classes expected by project_io and geometry helpers.
        self.Wall = Wall
        self.Room = Room
        self.FloorOpening = FloorOpening
        self.Fixture = Fixture
        self.Column = Column
        self.ColumnConstraint = ColumnConstraint
        self.Text = Text
        self.Dimension = Dimension
        self.DimensionChain = DimensionChain
        self.LeaderCallout = LeaderCallout
        self.Circle = Circle
        self.Arc = Arc
        self.Roof = Roof
        self.RoofEdge = RoofEdge

        self.undo_stack: list[Any] = []
        self.redo_stack: list[Any] = []
        self.selected_items: list[dict[str, Any]] = []
        self.clipboard: list[object] = []
        self.existing_ids: list[str] = []
        self.generate_identifier = generate_identifier
        self._roof_edge_markings: dict[str, str] = {}

        self.takeoff_state: dict[str, object] = {
            "assumptions": {},
            "overrides": {},
            "custom_items": [],
            "reference": None,
        }
        self.print_settings: object | None = None
        self.custom_assets: list[object] = []
        self.overrides_3d: dict[str, object] = {}
        self.views_3d: dict[str, object] = {}
        self.blender_sync_state: dict[str, object] = {}
        self.plugin_extensions: dict[str, dict[str, bytes]] = {}
        self.plugin_xml_extensions: dict[str, str] = {}

        for attr in CONTENT_LIST_ATTRS:
            setattr(self, attr, [])
        for attr in TRANSIENT_NONE_ATTRS:
            setattr(self, attr, None)
        for attr in TRANSIENT_FALSE_ATTRS:
            setattr(self, attr, False)

        # Wall / editing transient attributes inspected by wall_cleanup / design checks.
        self.handle_radius: int = 15

        reset_canvas_content(self)
        if not hasattr(self, "site_plans"):
            self.site_plans = []

        self.window_width: int = 1280
        self.window_height: int = 800
        self._dirty: bool = False

    def emit(self, signal_name: str, *_args: object) -> None:
        """Record state-change emissions in headless mode without GTK signals."""
        if signal_name == "content-changed":
            self._dirty = True

    def queue_draw(self) -> None:
        """No-op draw invalidation for headless execution."""

    def get_layer_by_id(self, layer_id: str) -> Layer | None:
        """Return the ``Layer`` matching ``layer_id``, or ``None`` if absent."""
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        return None

    def get_level_by_id(self, level_id: str) -> Level | None:
        """Return the ``Level`` matching ``level_id``, or ``None`` if absent."""
        for level in self.levels:
            if level.id == level_id:
                return level
        return None

    def add_layer(
        self,
        name: str | None = None,
        level_id: str | None = None,
    ) -> Layer:
        """Create and append a new ``Layer`` on the target or active level."""
        target_level_id = level_id or self.active_layer_level_id()
        layer_name = name or f"Layer {len(self.layers)}"
        layer = Layer(
            id=generate_identifier("layer"),
            name=layer_name,
            visible=True,
            locked=False,
            opacity=1.0,
            level_id=target_level_id,
        )
        self.layers.append(layer)
        self.active_layer_id = layer.id
        self.save_state()
        self.emit("content-changed")
        return layer

    def active_layer_level_id(self) -> str:
        """Return the active level ID, falling back to the first level."""
        if self.active_level_id:
            return self.active_level_id
        if self.levels:
            return self.levels[0].id
        return ""

    def add_level(
        self,
        name: str | None = None,
        elevation: float | None = None,
    ) -> Level:
        """Create a new story ``Level`` (elevation in inches) and default layer."""
        if elevation is None:
            if self.levels:
                elevation = max(lvl.elevation for lvl in self.levels) + 108.0
            else:
                elevation = 0.0
        level_name = name or f"Level {len(self.levels) + 1}"
        level = Level(
            id=generate_identifier("level"),
            name=level_name,
            elevation=float(elevation),
        )
        self.levels.append(level)
        default_layer = Layer(
            id=generate_identifier("layer"),
            name=f"{level_name} - Default",
            visible=True,
            locked=False,
            opacity=1.0,
            level_id=level.id,
        )
        self.layers.append(default_layer)
        self.active_level_id = level.id
        self.active_layer_id = default_layer.id
        self.save_state()
        self.emit("content-changed")
        return level


_ALLOWED_PROJECT_SUFFIXES: tuple[str, ...] = (".esk", ".xml")


def _validate_project_filepath(filepath: str) -> str:
    """Validate that an MCP project filepath is a non-directory ``.esk``/``.xml`` path."""
    if "\x00" in filepath:
        raise ValueError("Project file path must not contain NUL bytes.")
    path = Path(filepath).expanduser()
    if path.suffix.lower() not in _ALLOWED_PROJECT_SUFFIXES:
        raise ValueError(
            f"Unsupported project file extension {path.suffix!r}; "
            "only '.esk' and '.xml' are permitted."
        )
    if path.exists() and path.is_dir():
        raise ValueError(f"Project file path is a directory: '{path}'")
    return str(path)


@dataclass
class McpSession:
    """Binds MCP tools to either a live GUI ``EstimatorApp`` or ``HeadlessCanvas``."""

    canvas: object
    app: object | None = None
    project_path: str | None = None
    on_mutated: Callable[[], None] | None = None
    _pre_snapshot_taken: bool = field(default=False, init=False)

    def get_current_project_path(self) -> str | None:
        """Return the active project file path if known."""
        if self.app is not None:
            return getattr(self.app, "current_filepath", None)
        return self.project_path

    def set_current_project_path(self, path: str | None) -> None:
        """Update the active project path in the session and optional app."""
        self.project_path = path
        if self.app is not None and hasattr(self.app, "current_filepath"):
            self.app.current_filepath = path

    def begin_mutation(self) -> None:
        """Ensure an undo baseline exists before applying a mutation."""
        undo_stack = getattr(self.canvas, "undo_stack", None)
        if isinstance(undo_stack, list) and not undo_stack:
            save_state = getattr(self.canvas, "save_state", None)
            if callable(save_state):
                save_state()
                self._pre_snapshot_taken = True
                return
        self._pre_snapshot_taken = False

    def commit_mutation(self, save_undo: bool = True) -> None:
        """Push an undo snapshot and notify the canvas/window of changes."""
        if save_undo:
            save_state = getattr(self.canvas, "save_state", None)
            if callable(save_state):
                save_state()

        emit = getattr(self.canvas, "emit", None)
        if callable(emit):
            emit("content-changed")
        queue_draw = getattr(self.canvas, "queue_draw", None)
        if callable(queue_draw):
            queue_draw()
        if self.on_mutated is not None:
            self.on_mutated()
        self._pre_snapshot_taken = False

    def load_project_file(self, filepath: str) -> dict[str, object]:
        """Open an ``.esk`` or ``.xml`` project file into the bound canvas."""
        resolved = _validate_project_filepath(filepath)
        if self.app is not None and hasattr(self.app, "_load_project_from_path"):
            self.app._load_project_from_path(resolved)
            if hasattr(self.app, "add_to_recent"):
                self.app.add_to_recent(resolved)
            if hasattr(self.app, "update_dirty_state"):
                self.app.update_dirty_state(False)
            self.project_path = getattr(self.app, "current_filepath", resolved)
        else:
            width, height = open_project(self.canvas, resolved)
            if hasattr(self.canvas, "window_width"):
                self.canvas.window_width = width
            if hasattr(self.canvas, "window_height"):
                self.canvas.window_height = height
            self.project_path = resolved
            if hasattr(self.canvas, "undo_stack"):
                self.canvas.undo_stack.clear()
            if hasattr(self.canvas, "redo_stack"):
                self.canvas.redo_stack.clear()
            save_state = getattr(self.canvas, "save_state", None)
            if callable(save_state):
                save_state()
        return {
            "opened": True,
            "project_path": self.get_current_project_path(),
        }

    def save_project_file(self, filepath: str | None = None) -> dict[str, object]:
        """Save the active project to ``filepath`` or the current project path."""
        target = filepath or self.get_current_project_path()
        if not target:
            raise ValueError("No project file path specified and no project is currently open.")
        resolved = _validate_project_filepath(target)

        if self.app is not None and hasattr(self.app, "_save_project_to_path"):
            self.app.current_filepath = resolved
            if hasattr(self.app, "_project_display_name"):
                self.app._project_display_name = None
            self.app._save_project_to_path(resolved)
            if hasattr(self.app, "add_to_recent"):
                self.app.add_to_recent(resolved)
            if hasattr(self.app, "update_dirty_state"):
                self.app.update_dirty_state(False)
            self.project_path = getattr(self.app, "current_filepath", resolved)
        else:
            width = int(getattr(self.canvas, "window_width", 1280) or 1280)
            height = int(getattr(self.canvas, "window_height", 800) or 800)
            save_project(self.canvas, width, height, resolved)
            self.project_path = resolved

        return {
            "saved": True,
            "project_path": self.get_current_project_path(),
        }

    def new_project(self) -> dict[str, object]:
        """Reset the bound canvas to a fresh empty project."""
        if self.app is not None and hasattr(self.app, "clear_canvas_and_reset"):
            self.app.clear_canvas_and_reset()
            self.project_path = None
        else:
            reset_canvas_content(self.canvas)
            if hasattr(self.canvas, "building_units"):
                self.canvas.building_units = []
            self.project_path = None
            if hasattr(self.canvas, "undo_stack"):
                self.canvas.undo_stack.clear()
            if hasattr(self.canvas, "redo_stack"):
                self.canvas.redo_stack.clear()
            save_state = getattr(self.canvas, "save_state", None)
            if callable(save_state):
                save_state()
        if self.on_mutated is not None:
            self.on_mutated()
        return {"reset": True, "project_path": None}
