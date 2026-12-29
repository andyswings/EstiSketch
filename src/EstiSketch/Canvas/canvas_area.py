import math
from typing import Optional, Tuple

from ..components import Layer, Level, is_layer_on_ground_floor
from ..models.building_units import BuildingUnit
from ..roof_components import Roof, RoofEdge
from .events_helpers import EventsHelpersMixin
from .utils import MAX_CANVAS_ZOOM, MIN_CANVAS_ZOOM, UtilsMixin
from .events_edit import EditEventsMixin
from .events_tools import CanvasToolsMixin
from .events_room import CanvasRoomMixin
from .events_wall import CanvasWallMixin
from .events_roof import CanvasRoofEventsMixin
from .events_selection import CanvasSelectionMixin
from .events_stair import CanvasStairEventsMixin
from .events_fixture import CanvasFixtureMixin
from .events_beam import CanvasBeamMixin
from .events_railing import CanvasRailingMixin
from .events_column import CanvasColumnMixin
from .render_stair import CanvasStairRendererMixin
from .canvas_tool import CanvasToolMixin
from .canvas_geometry import CanvasGeometryMixin
from .canvas_state import CanvasStateMixin
from .canvas_events import CanvasEventsMixin
from .canvas_draw import CanvasDrawMixin
from .canvas_groups import CanvasGroupMixin
from .blueprint import CanvasBlueprintMixin
from .blueprint_straighten import CanvasBlueprintStraightenMixin
from ..snapping_manager import SnappingManager
from ..components import (
    Wall, Room, FloorOpening, Fixture, Column, ColumnConstraint, ParametricConstraint,
    Beam, Railing, Text, Dimension, Layer, Level, DimensionChain, LeaderCallout, ObjectGroup,
)
from ..measurement_utils import MeasurementConverter
from gi.repository import Gtk, Gdk, GObject
import gi
gi.require_version('Gtk', '4.0')


class CanvasArea(Gtk.DrawingArea,
                 CanvasDrawMixin,
                 CanvasGroupMixin,
                 CanvasEventsMixin,
                 CanvasBlueprintMixin,
                 CanvasBlueprintStraightenMixin,
                 CanvasStateMixin,
                 CanvasGeometryMixin,
                 CanvasToolMixin,
                 CanvasSelectionMixin,
                 CanvasWallMixin,
                 CanvasRoofEventsMixin,
                 CanvasStairEventsMixin,
                 CanvasStairRendererMixin,
                 CanvasFixtureMixin,
                 CanvasColumnMixin,
                 CanvasBeamMixin,
                 CanvasRailingMixin,
                 CanvasRoomMixin,
                 CanvasToolsMixin,
                 EditEventsMixin,
                 UtilsMixin,
                 EventsHelpersMixin):

    __gtype_name__ = 'CanvasArea'
    __gsignals__ = {
        # when selection changes, send the new list of selected items
        'selection-changed': (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        # when tool hint needs updating
        'status-update': (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        # when configuration changes
        'config-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
        # when canvas content changes (objects added/removed/properties changed)
        'content-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
        # when active tool mode or in-progress tool state changes
        'tool-state-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, config_constants):
        super().__init__()
        self.config = config_constants
        self.converter = MeasurementConverter()

        self.set_focusable(True)
        self.grab_focus()
        self.set_hexpand(True)
        self.set_vexpand(True)
        self.set_draw_func(self.on_draw)

        # Zoom and pan
        self.zoom = self.config.DEFAULT_ZOOM_LEVEL
        self.ruler_offset = 80
        self.offset_x = self.ruler_offset
        self.offset_y = self.ruler_offset
        self.mouse_x: float | None = None
        self.mouse_y: float | None = None
        self._pinch_last_scale: float | None = None

        # ID stack
        self.existing_ids = []

        # Layers system - max 24 layers
        self.MAX_LAYERS = 24
        default_level_id = self.generate_identifier("level", self.existing_ids)
        self.existing_ids.append(default_level_id)
        default_layer_id = self.generate_identifier("layer", self.existing_ids)
        self.existing_ids.append(default_layer_id)

        # Level system
        self.levels = [
            Level(id=default_level_id, name="Level 1", elevation=0.0)
        ]
        self.active_level_id = default_level_id
        self.show_all_levels = False
        # Level onion-skinning ghosting (None = off, "below", "above", or level ID)
        self.ghost_level_id = None
        self.ghost_opacity = 0.25
        self._rendering_ghost_level = None
        # Takeoff setting: also cut the lower level's ceiling under stairs
        self.cut_lower_ceiling_under_stairs = False
        # Compass rose / north azimuth (degrees clockwise from straight up)
        self.north_angle = 0.0
        self.dragging_compass = False
        self._compass_hover = False
        self._compass_drag_moved = False
        self._compass_click_consumed = False

        self.building_units: list[BuildingUnit] = []
        self.show_unit_overlay: bool = False
        self.layers = [Layer(
            id=default_layer_id,
            name="Layer 0",
            visible=True,
            locked=False,
            opacity=1.0,
            level_id=default_level_id  # Default layer assigned to default level
        )]
        self.active_layer_id = default_layer_id

        # Wall drawing state
        self.walls = []
        self.current_wall = None
        self.drawing_wall = False
        self.wall_hover_measurements = None
        self.wall_sets = []

        # Curved wall state (for 3-point arc walls)
        self.wall_curve_mode = False  # True when waiting for arc bulge point (3rd click)
        self.wall_curve_point: Optional[Tuple[float, float]] = None  # The arc bulge point for preview

        self.auto_dimension_mode = False
        self.last_wall_angle = None

        # Wall editing state
        self.editing_wall = None     # The wall being edited
        self.editing_handle = None   # "start" or "end"
        self.handle_radius: int = 15      # device pixels for hit detection

        # Polyline drawing state
        # current segments (list of Polyline)
        self.polylines = []
        self.current_polyline_start = None  # last click point
        self.current_polyline_preview = None   # live endpoint while moving
        self.drawing_polyline = False      # are we in the middle of drawing?
        self.polyline_sets = []            # list of finished polyline lists

        # Room drawing state
        self.rooms = []                # Finalized Room objects
        self.current_room_points = []  # Manual room drawing points
        self.current_room_preview = None  # Live preview point (snapped)

        # Polygon roof drawing & direct editing state
        self.current_roof_polygon_points = []
        self.current_roof_polygon_preview = None
        self.roof_polygon_draw_shape = "polygon"  # "polygon" | "rectangle"
        self.roof_polygon_default_style = "gable"  # "gable" | "hip" | "shed"
        self.roof_polygon_rect_start = None
        self.dragging_roof_vertex = None

        # Manual floor opening state
        self.floor_openings = []
        self.current_opening_points = []
        self.current_opening_preview = None

        # List of door placements; each item is a tuple: (wall, door,
        # position_ratio)
        self.doors = []
        # List of window placements; each item is a tuple: (wall, window,
        # position_ratio)
        self.windows = []
        self.texts = []  # List of Text objects
        self.active_text_style_id: str = ""

        # Dimension drawing state
        self.dimensions = []  # List of finalized Dimension objects
        self.drawing_dimension = False  # Flag for dimension mode
        self.dimension_start = None  # First click point (x, y)
        self.dimension_end = None  # Second click point (x, y)
        self.dimension_offset_preview: Optional[Tuple[float, float]] = None  # Mouse position for offset preview
        self.drawing_radial_dimension = False
        self.radial_dim_center: Optional[Tuple[float, float]] = None
        self.radial_dim_radius: Optional[float] = None
        self.radial_dim_target: Optional[Tuple[str, str]] = None
        self.radial_dim_mode: str = "radial"  # "radial" or "diameter"

        # Dimension chain & leader callout state
        self.dimension_chains = []  # List of DimensionChain objects
        self.drawing_dimension_chain = False
        self.dimension_chain_points = []
        self.dimension_chain_offset = None
        self.dimension_chain_preview_point = None

        self.leader_callouts = []  # List of LeaderCallout objects
        self.drawing_leader = False
        self.leader_tip = None
        self.leader_elbow = None
        self.leader_preview_point = None

        # Alignment snapping (used for walls and rooms)
        self.alignment_candidate = None
        self.raw_current_end = None
        from ..geometry.inline_measurement import InlineMeasurementState

        self.inline_measure = InlineMeasurementState()

        self.snap_type = "none"
        # Face-flush guide (line_start, line_end, kind) shown while editing
        # an existing wall; None when no face snap is active.
        self.edit_face_guide = None
        self.tool_mode: Optional[str] = None  # "draw_walls" or "draw_rooms"

        # Project-level takeoff state (assumptions, overrides, custom items, reference)
        self.takeoff_state = {
            "assumptions": {},
            "overrides": {},
            "custom_items": [],
            "reference": None,
        }

        # Print / PDF plot settings (dict, see Printing.print_settings)
        self.print_settings = None

        # Native 3D / .esk bundle state (custom assets, Blender overrides, 3D camera views)
        self.custom_assets = []
        self.overrides_3d = {}
        self.views_3d = {}
        self.blender_sync_state = {}
        self.plugin_extensions: dict[str, dict[str, bytes]] = {}
        self.plugin_xml_extensions: dict[str, str] = {}

        # Undo/Redo stacks
        self.undo_stack = []
        self.redo_stack = []

        # Selection variables
        self.selected_items = []
        self.box_selecting = False
        self.box_select_start = (0, 0)
        self.box_select_end = (0, 0)

        # Clipboard for copy/paste operations
        self.clipboard = []

        self.Wall = Wall
        self.Room = Room
        self.FloorOpening = FloorOpening
        self.Fixture = Fixture
        self.Column = Column
        self.ColumnConstraint = ColumnConstraint
        self.ParametricConstraint = ParametricConstraint
        self.parametric_constraints: list[ParametricConstraint] = []
        self.Text = Text
        self.Dimension = Dimension
        self.DimensionChain = DimensionChain
        self.LeaderCallout = LeaderCallout
        from ..components import Circle, Arc
        self.Circle = Circle
        self.Arc = Arc

        # Circle drawing state
        self.circles = []
        self.drawing_circle = False
        self.circle_center = None
        self.circle_radius_preview: Optional[float] = None

        # Arc drawing state
        self.arcs = []
        self.drawing_arc = False
        self.arc_start = None
        self.arc_end = None
        self.arc_preview_point = None

        # Roof state
        self.roofs = []  # List of Roof objects
        self.Roof = Roof
        self.RoofEdge = RoofEdge

        # Stair state
        self.stairs = []  # List of Stair objects

        # Architectural fixtures, cabinetry & appliances state
        self.fixtures = []
        self._init_fixture_state()

        # Columns / Posts & symmetry constraints
        self._init_column_state()

        # Structural & decorative beams
        self._init_beam_state()

        # Standalone railings / guardrails
        self._init_railing_state()

        # Object groups state
        self.groups = []  # List of ObjectGroup objects
        self.ObjectGroup = ObjectGroup
        self.dragging_group = None
        self.rotating_group = None
        self.scaling_group = None

        # Blueprint underlay state
        self._init_blueprint_state()

        # Initialize snapping manager
        self.snap_manager = SnappingManager(
            snap_enabled=self.config.SNAP_ENABLED,
            snap_threshold=self.config.SNAP_THRESHOLD,
            config=self.config,
            zoom=self.zoom
        )

        # Set up input controllers (delegated to the events mixin)
        scroll_controller = Gtk.EventControllerScroll.new(
            Gtk.EventControllerScrollFlags.VERTICAL
        )
        scroll_controller.connect("scroll", self.on_scroll)
        self.add_controller(scroll_controller)
        self._scroll_controller = scroll_controller

        drag_gesture = Gtk.GestureDrag.new()
        drag_gesture.connect("drag-begin", self.on_drag_begin)
        drag_gesture.connect("drag-update", self.on_drag_update)
        drag_gesture.connect("drag-end", self.on_drag_end)
        self.add_controller(drag_gesture)

        # Register click_gesture after drag_gesture (GTK4 prepends controllers,
        # so click_gesture runs before drag_gesture on press).
        click_gesture = Gtk.GestureClick.new()
        click_gesture.connect("pressed", self.on_click_pressed)
        click_gesture.connect("released", self.on_click)
        self.add_controller(click_gesture)

        motion_controller = Gtk.EventControllerMotion.new()
        motion_controller.connect("motion", self.on_motion)
        motion_controller.connect("leave", self._on_pointer_leave)
        self.add_controller(motion_controller)

        pinch_gesture = Gtk.GestureZoom.new()
        pinch_gesture.connect("begin", self.on_zoom_begin)
        pinch_gesture.connect("scale-changed", self.on_zoom_changed)
        pinch_gesture.connect("end", self.on_zoom_end)
        pinch_gesture.connect("cancel", self.on_zoom_end)
        self.add_controller(pinch_gesture)
        self._pinch_gesture = pinch_gesture

        # Create a gesture click dedicated to right-click (secondary button)
        right_click_gesture = Gtk.GestureClick.new()
        # Listen for right-click events.
        right_click_gesture.set_button(Gdk.BUTTON_SECONDARY)
        right_click_gesture.connect("pressed", self.on_right_click)
        self.add_controller(right_click_gesture)

    def adjust_zoom(self, factor: float, center_x: float, center_y: float) -> None:
        """Adjust canvas zoom level around a widget-space anchor point.

        Args:
            factor: Multiplicative dimensionless zoom factor (> 0.0).
            center_x: Horizontal zoom anchor in widget coordinates (pixels).
            center_y: Vertical zoom anchor in widget coordinates (pixels).
        """
        invalid_factor = not math.isfinite(factor) or factor <= 0.0
        invalid_zoom = not math.isfinite(self.zoom) or self.zoom <= 0.0
        if invalid_factor or invalid_zoom:
            return
        new_zoom = max(MIN_CANVAS_ZOOM, min(MAX_CANVAS_ZOOM, self.zoom * factor))
        effective_factor = new_zoom / self.zoom
        # Adjust offsets using effective_factor so clamped zoom stops cleanly without drifting.
        self.offset_x = center_x - effective_factor * (center_x - self.offset_x)
        self.offset_y = center_y - effective_factor * (center_y - self.offset_y)
        self.zoom = new_zoom
        self.queue_draw()


    def reset_zoom(self):
        self.zoom = 1.0
        self.offset_x = 0
        self.offset_y = 0
        self.queue_draw()


    def update_hint(self, message):
        """Emit status-update signal with message."""
        self.emit('status-update', message)

    def clear(self):
        """Clear all drawing elements from the canvas."""
        self.print_settings = None
        self.ghost_level_id = None
        self.ghost_opacity = 0.25
        self._rendering_ghost_level = None
        self.north_angle = 0.0
        self.dragging_compass = False
        self._compass_hover = False
        self.walls = []
        self.wall_sets = []
        self.rooms = []
        self.floor_openings = []
        self.doors = []
        self.windows = []
        self.polylines = []
        self.polyline_sets = []
        self.dimensions = []
        self.dimension_chains = []
        self.leader_callouts = []
        self.texts = []
        self.circles = []
        self.arcs = []
        self.roofs = []
        self.stairs = []
        self.fixtures = []
        if hasattr(self, "_reset_fixture_interaction_state"):
            self._reset_fixture_interaction_state()
        self.columns = []
        self.column_constraints = []
        self.parametric_constraints = []
        if hasattr(self, "_reset_column_interaction_state"):
            self._reset_column_interaction_state()
        self.beams = []
        if hasattr(self, "_reset_beam_interaction_state"):
            self._reset_beam_interaction_state()
        self.railings = []
        if hasattr(self, "_reset_railing_interaction_state"):
            self._reset_railing_interaction_state()
        self.groups = []
        self.dragging_group = None
        self.rotating_group = None
        self.scaling_group = None
        self.reset_blueprints()

        # Clear selection
        self.selected_items = []

        # Reset drawing states
        self.current_wall = None
        self.drawing_wall = False
        self.wall_hover_measurements = None
        self.current_room_points = []
        self.current_room_preview = None
        self.current_opening_points = []
        self.current_opening_preview = None
        self.current_polyline_start = None
        self.current_polyline_preview = None
        self.drawing_polyline = False
        self.drawing_dimension = False
        self.dimension_start = None
        self.dimension_end = None
        self.dimension_offset_preview = None
        self.drawing_radial_dimension = False
        self.radial_dim_center = None
        self.radial_dim_radius = None
        self.radial_dim_target = None
        self.drawing_circle = False
        self.circle_center = None
        self.circle_radius_preview: Optional[float] = None
        self.drawing_arc = False
        self.arc_start = None
        self.arc_end = None
        self.arc_preview_point = None

        # Clear undo/redo stacks
        self.undo_stack = []
        self.redo_stack = []

        # Clear existing IDs (if applicable, depends on how IDs are managed)
        self.existing_ids = []

        # Load levels and layers from config (assuming this method re-initializes them)
        # If _initialize_levels_and_layers() is meant to be called here, it should be defined.
        # For now, assuming it's a placeholder or will be added elsewhere.
        # self._initialize_levels_and_layers()

        self.queue_draw()

        self.emit('selection-changed', self.selected_items)


    # ─────────────────────────────────────────────────────────────────────────
    # Layer Management Methods
    # ─────────────────────────────────────────────────────────────────────────

    def add_layer(
        self, name: Optional[str] = None, level_id: Optional[str] = None
    ) -> Optional[str]:
        """Add a new layer and return its ID. Returns None if max layers reached."""
        if len(self.layers) >= self.MAX_LAYERS:
            print(f"Cannot add more than {self.MAX_LAYERS} layers")
            return None

        existing_ids = list(self.existing_ids) + [
            layer.id for layer in self.layers
        ]
        new_layer_id = self.generate_identifier("layer", existing_ids)
        self.existing_ids.append(new_layer_id)
        layer_num = len(self.layers)
        layer_name = name if name else f"Layer {layer_num}"

        # Default to active level if not specified
        if level_id is None:
            # If show all levels is on, maybe we should ask user?
            # For now default to active level
            level_id = self.active_level_id

        new_layer = Layer(
            id=new_layer_id,
            name=layer_name,
            visible=True,
            locked=False,
            opacity=1.0,
            level_id=level_id
        )
        self.layers.append(new_layer)
        return new_layer_id

    def remove_layer(self, layer_id: str) -> bool:
        """Remove a layer by ID. Cannot remove last layer. Returns True if removed."""
        if len(self.layers) <= 1:
            print("Cannot remove the last layer")
            return False

        for i, layer in enumerate(self.layers):
            if layer.id == layer_id:
                self.layers.pop(i)
                self.deselect_items_on_layer(layer_id)
                # If active layer was removed, ensure a valid active layer for current level
                if self.active_layer_id == layer_id:
                    self._ensure_valid_active_layer()
                return True
        return False

    def get_layer_by_id(self, layer_id: str):
        """Get a Layer object by its ID."""
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        return None

    def set_active_layer(self, layer_id: str) -> bool:
        """Set the active layer by ID. Returns True if successful."""
        layer = self.get_layer_by_id(layer_id)
        if layer:
            if not self.show_all_levels and layer.level_id and layer.level_id != self.active_level_id:
                return False
            self.active_layer_id = layer_id
            self.queue_draw()

            return True
        return False

    def get_visible_layer_ids(self) -> set:
        """Get set of IDs for all visible layers."""
        return {layer.id for layer in self.layers if layer.visible}

    def get_locked_layer_ids(self) -> set:
        """Get set of IDs for all locked layers."""
        return {layer.id for layer in self.layers if layer.locked}

    def is_object_on_visible_layer(self, obj) -> bool:
        """
        Check if an object is on a visible layer.
        Taking into account:
        1. Layer visibility flag
        2. Active Level (unless show_all_levels or global layer)
        """
        layer_id = getattr(obj, 'layer_id', '')
        if not layer_id:
            return False if getattr(self, '_rendering_ghost_level', None) else True

        layer = self.get_layer_by_id(layer_id)
        if not layer:
            return False if getattr(self, '_rendering_ghost_level', None) else True  # Legacy/Fallback

        if not layer.visible:
            return False

        # Check object-level visibility
        if hasattr(obj, 'visible') and not obj.visible:
            return False

        # Check group-level visibility
        group = self.get_group_for_object(obj) if hasattr(self, 'get_group_for_object') else None
        if group is not None and not group.visible:
            return False

        ghost_level = getattr(self, '_rendering_ghost_level', None)
        if ghost_level:
            # Ghost pass only renders layers explicitly assigned to the ghost level
            return bool(layer.level_id) and layer.level_id == ghost_level

        # Check level filtering
        if self.show_all_levels:
            return True

        # Global layers (empty level_id) are always visible
        if not layer.level_id:
            return True

        # Otherwise must match active level
        return layer.level_id == self.active_level_id

    def is_object_on_locked_layer(self, obj) -> bool:
        """Check if an object is on a locked layer or is individually locked."""
        # Check object-level lock
        if hasattr(obj, 'locked') and obj.locked:
            return True

        # Check group-level lock
        group = self.get_group_for_object(obj) if hasattr(self, 'get_group_for_object') else None
        if group is not None and group.locked:
            return True

        layer_id = getattr(obj, 'layer_id', '')
        if not layer_id:  # Empty layer_id means not locked by layer
            return False
        return layer_id in self.get_locked_layer_ids()

    def get_object_opacity(self, obj) -> float:
        """Get the opacity of an object based on its layer."""
        layer_id = getattr(obj, 'layer_id', '')
        if not layer_id:
            return 1.0

        layer = self.get_layer_by_id(layer_id)
        if layer:
            # Focus Mode Logic
            if getattr(self.config, "LAYER_FOCUS_MODE", False):
                # If active layer is not found (shouldn't happen), default to 1.0
                active_layer = self.get_layer_by_id(self.active_layer_id)
                if not active_layer:
                    return 1.0

                # Determine if object's layer is active or above/below
                # Layers are ordered bottom to top in self.layers
                try:
                    obj_layer_index = self.layers.index(layer)
                    active_layer_index = self.layers.index(active_layer)

                    if obj_layer_index < active_layer_index:
                        return 0.25  # Below active layer -> dimmed
                    else:
                        return 1.0   # Active or above -> full opacity
                except ValueError:
                    return 1.0 # Fallback if layer not in list

            # Normal Mode: use layer opacity
            return layer.opacity
        return 1.0

    def get_objects_by_layer_id(self, layer_id: str):
        """Return a list of (type_name, object) tuples for all objects on the given layer."""
        objects = []
        
        # Walls
        for wall_set in self.wall_sets:
            for wall in wall_set:
                if wall.layer_id == layer_id:
                    objects.append(("wall", wall))
                    
        # Rooms
        for room in self.rooms:
            if room.layer_id == layer_id:
                objects.append(("room", room))

        # Floor openings
        for opening in getattr(self, "floor_openings", []):
            if getattr(opening, "layer_id", "") == layer_id:
                objects.append(("floor_opening", opening))
                
        # Doors
        for item in self.doors:
            # item is (wall, door, ratio)
            if item[1].layer_id == layer_id:
                objects.append(("door", item[1]))
                
        # Windows
        for item in self.windows:
            if item[1].layer_id == layer_id:
                objects.append(("window", item[1]))
                
        # Text
        for text in self.texts:
            if text.layer_id == layer_id:
                objects.append(("text", text))
                
        # Dimensions
        for dim in self.dimensions:
            if dim.layer_id == layer_id:
                objects.append(("dimension", dim))

        # Dimension chains
        for chain in getattr(self, 'dimension_chains', []):
            if chain.layer_id == layer_id:
                objects.append(("dimension_chain", chain))

        # Leader callouts
        for callout in getattr(self, 'leader_callouts', []):
            if callout.layer_id == layer_id:
                objects.append(("leader_callout", callout))
                
        # Polylines
        for poly_set in self.polyline_sets:
            for poly in poly_set:
                if poly.layer_id == layer_id:
                    objects.append(("polyline", poly))

        # Circles
        for circle in self.circles:
            if circle.layer_id == layer_id:
                objects.append(("circle", circle))

        # Arcs
        for arc in self.arcs:
            if arc.layer_id == layer_id:
                objects.append(("arc", arc))
                
        # Roofs
        if hasattr(self, 'roofs'):
            for roof in self.roofs:
                 if getattr(roof, 'layer_id', '') == layer_id:
                    objects.append(("roof", roof))
    
        # Stairs
        if hasattr(self, 'stairs'):
            for stair in self.stairs:
                if getattr(stair, 'layer_id', '') == layer_id:
                    objects.append(("stair", stair))

        # Fixtures
        for fix in getattr(self, "fixtures", []):
            if getattr(fix, "layer_id", "") == layer_id:
                objects.append(("fixture", fix))

        # Columns
        for col in getattr(self, "columns", []):
            if getattr(col, "layer_id", "") == layer_id:
                objects.append(("column", col))

        # Beams
        for beam in getattr(self, "beams", []):
            if getattr(beam, "layer_id", "") == layer_id:
                objects.append(("beam", beam))

        # Railings
        for rail in getattr(self, "railings", []):
            if getattr(rail, "layer_id", "") == layer_id:
                objects.append(("railing", rail))

        return objects

    # ─────────────────────────────────────────────────────────────────────────
    # Level Management Methods
    # ─────────────────────────────────────────────────────────────────────────

    def add_level(self, name: str) -> str:
        """Add a new level and return its ID."""
        existing_ids = list(self.existing_ids) + [
            level.id for level in self.levels
        ]
        new_id = self.generate_identifier("level", existing_ids)
        self.existing_ids.append(new_id)

        # Calculate default elevation
        elevation = 0.0
        default_height = getattr(self.config, 'DEFAULT_LEVEL_HEIGHT', 96.0)
        
        if self.levels:
            # Use the configured default height as the offset from the previous level
            # satisfying the user's expectation that the setting controls the spacing
            elevation = self.levels[-1].elevation + default_height

        from ..components import Level
        new_level = Level(id=new_id, name=name, elevation=elevation, height=default_height)
        self.levels.append(new_level)

        # Auto-link existing stairs that previously had no upper destination level.
        linked_any = False
        for stair in getattr(self, "stairs", []):
            if not getattr(stair, "end_level_id", "") and getattr(stair, "start_level_id", ""):
                if hasattr(self, "_get_next_level_up") and self._get_next_level_up(stair.start_level_id) == new_id:
                    stair.end_level_id = new_id
                    linked_any = True
        if linked_any:
            if hasattr(self, "update_stairs_for_level_change"):
                self.update_stairs_for_level_change(new_id)
            from ..geometry.room_holes import sync_stair_holes
            sync_stair_holes(self)
        return new_id

    def remove_level(self, level_id: str) -> bool:
        """Remove a level. Cannot remove the last level."""
        if len(self.levels) <= 1:
            return False

        for i, level in enumerate(self.levels):
            if level.id == level_id:
                self.levels.pop(i)
                if getattr(self, "ghost_level_id", None) == level_id:
                    self.ghost_level_id = None
                # If active level removed, switch to first
                if self.active_level_id == level_id:
                    self.active_level_id = self.levels[0].id
                    # Also switch active layer if it belonged to removed level
                    active_layer = self.get_layer_by_id(self.active_layer_id)
                    if active_layer and active_layer.level_id == level_id:
                        # Find a layer on the new active level or global
                        self._ensure_valid_active_layer()
                return True
        return False

    def set_active_level(self, level_id: str):
        """Set the active level and refresh visibility."""
        # Validate ID
        if not any(l.id == level_id for l in self.levels):
            return

        self.active_level_id = level_id

        # Ensure active layer is valid for this level
        self._ensure_valid_active_layer()

        # Deselect any items that are no longer on a visible layer for this level
        self.deselect_non_visible_items()

        self.queue_draw()

    def resolve_ghost_level_id(self):
        """Return the concrete level ID to render as an onion-skin ghost, or None."""
        if getattr(self, "show_all_levels", False):
            return None
        target = getattr(self, "ghost_level_id", None)
        if not target:
            return None
        levels = list(getattr(self, "levels", []))
        if not levels:
            return None
        if target in ("below", "above"):
            ordered = [lv for _, lv in sorted(
                enumerate(levels),
                key=lambda item: (getattr(item[1], "elevation", 0.0), item[0]),
            )]
            active_idx = next(
                (i for i, lv in enumerate(ordered) if lv.id == self.active_level_id),
                None,
            )
            if active_idx is None:
                return None
            adj_idx = active_idx - 1 if target == "below" else active_idx + 1
            if 0 <= adj_idx < len(ordered):
                return ordered[adj_idx].id
            return None
        if target == self.active_level_id:
            return None
        if any(lv.id == target for lv in levels):
            return target
        return None

    def set_ghost_level(self, level_id) -> None:
        """Set the onion-skinning ghost level (None, 'below', 'above', or level ID)."""
        self.ghost_level_id = level_id or None
        self.queue_draw()

    def set_ghost_opacity(self, opacity: float) -> None:
        """Set the onion-skinning ghost opacity (clamped to 0.05..0.80)."""
        self.ghost_opacity = max(0.05, min(0.80, float(opacity)))
        self.queue_draw()


    def _initialize_levels_and_layers(self):
        """Initializes levels and layers, typically called on clear or load."""
        # This method was referenced in the provided snippet for 'clear',
        # but not defined in the original document.
        # Assuming it would handle setting up default levels and layers.
        # For now, it's an empty placeholder.
        pass

    def _ensure_valid_active_layer(self) -> None:
        """Ensure the active layer belongs to the active level (or global) and prefer visible."""
        active_layer = self.get_layer_by_id(self.active_layer_id)
        show_all = bool(getattr(self, "show_all_levels", False))
        on_level_ok = active_layer is not None and (
            show_all or not active_layer.level_id or active_layer.level_id == self.active_level_id
        )

        # Preserve explicitly selected visible layers on the active level (even if locked)
        # so locked-layer placement warnings continue to work as expected.
        if on_level_ok and active_layer is not None and getattr(active_layer, "visible", True):
            return

        layers = list(getattr(self, "layers", []))
        on_level = [ly for ly in layers if ly.level_id == self.active_level_id]
        global_layers = [ly for ly in layers if not ly.level_id]

        candidates = [
            next((ly for ly in on_level if ly.visible and not ly.locked), None),
            next((ly for ly in global_layers if ly.visible and not ly.locked), None),
            next((ly for ly in on_level if ly.visible), None),
            next((ly for ly in global_layers if ly.visible), None),
            active_layer if on_level_ok else None,
            on_level[0] if on_level else None,
            global_layers[0] if global_layers else None,
        ]
        chosen = next((ly for ly in candidates if ly is not None), None)
        if chosen is not None:
            self.active_layer_id = chosen.id
            return

        # If all else fails, create a default layer for this level
        new_id = self.add_layer(f"Layer {len(self.layers)}", level_id=self.active_level_id)
        if new_id:
            self.active_layer_id = new_id
        elif self.layers:
            self.active_layer_id = self.layers[0].id

    def delete_selected(self):
        """
        Delete the currently selected object(s) from the canvas.
        Supports walls, rooms, polylines, doors, windows, and stairs.
        """
        if not self.selected_items:
            return

        room_vertices_to_delete = {}  # room_identifier -> list of indices
        opening_vertices_to_delete = {}  # opening_identifier -> list of indices

        sub_types = {
            "vertex", "opening_vertex", "roof_line", "roof_line_handle",
            "wall_handle", "curved_wall_handle", "polyline_handle",
            "dimension_handle", "dimension_chain_handle", "leader_handle",
            "circle_handle", "arc_handle", "stair_handle",
        }
        whole_selected_ids = set()
        if hasattr(self, "extract_selection_object"):
            for it in self.selected_items:
                if it.get("type") in sub_types:
                    continue
                ext = self.extract_selection_object(it)
                if ext and getattr(ext[1], "identifier", ""):
                    whole_selected_ids.add(ext[1].identifier)

        kept_items = []
        for item in list(self.selected_items):
            item_type = item.get("type") # Get type once for cleaner checks

            # Skip locked objects/groups
            extracted = self.extract_selection_object(item) if hasattr(self, "extract_selection_object") else None
            if extracted and self.is_object_on_locked_layer(extracted[1]):
                kept_items.append(item)
                continue

            # Grouped members cannot be deleted individually or via sub-handles/vertices
            if hasattr(self, "get_group_for_selection_item"):
                grp = self.get_group_for_selection_item(item)
                if grp is not None:
                    if item_type in sub_types:
                        kept_items.append(item)
                        continue
                    live_member_ids = {
                        getattr(o, "identifier", "")
                        for _, o in self.get_group_members(grp)
                        if getattr(o, "identifier", "")
                    }
                    if not live_member_ids.issubset(whole_selected_ids):
                        kept_items.append(item)
                        continue

            # Walls
            if item_type == "wall":
                selected_id = item["object"].identifier
                for wall_set in self.wall_sets:
                    for wall in wall_set:
                        if wall.identifier == selected_id:
                            wall_set.remove(wall)

                    # If wall set is empty remove it
                    if len(wall_set) == 0:
                        self.wall_sets.remove(wall_set)

            # Rooms
            elif item_type == "room":
                target_room = item["object"]
                if target_room in self.rooms:
                    self.rooms.remove(target_room)

            # Floor openings & vertices
            elif item_type == "floor_opening":
                target_opening = item["object"]
                if target_opening in getattr(self, "floor_openings", []):
                    self.floor_openings.remove(target_opening)

            elif item_type == "opening_vertex":
                opening_obj, idx = item["object"]
                opening_vertices_to_delete.setdefault(opening_obj.identifier, []).append(idx)

            # Vertices
            elif item_type == "vertex":
                # item["object"] is (room, index)
                room = item["object"][0]
                index = item["object"][1]
                if room.identifier not in room_vertices_to_delete:
                    room_vertices_to_delete[room.identifier] = []
                room_vertices_to_delete[room.identifier].append(index)

            # Polylines: search and remove from polyline_sets (list of lists)
            elif item_type == "polyline":
                # selection entries may come from click (object only) or
                # box-select (object + identifier)
                selected_obj = item.get("object")
                selected_id = item.get("identifier") or getattr(
                    selected_obj, "identifier", None)
                # iterate over a copy so removals are safe
                for poly_list in list(self.polyline_sets):
                    found_index = None
                    # find the exact segment by identity or by identifier
                    for idx, segment in enumerate(poly_list):
                        if segment is selected_obj or (
                            selected_id is not None and getattr(
                                segment, "identifier", None) == selected_id):
                            found_index = idx
                            break
                    if found_index is not None:
                        del poly_list[found_index]
                    if len(poly_list) == 0:
                        self.polyline_sets.remove(poly_list)
            # Doors
            elif item_type == "door":
                # item["object"] is (wall, door, ratio) tuple
                door_tuple = item["object"]
                if door_tuple in self.doors:
                    self.doors.remove(door_tuple)
            # Windows
            elif item_type == "window":
                # item["object"] is (wall, window, ratio) tuple
                window_tuple = item["object"]
                if window_tuple in self.windows:
                    self.windows.remove(window_tuple)

            # Text
            elif item_type == "text":
                text_obj = item["object"]
                if text_obj in self.texts:
                    self.texts.remove(text_obj)

            # Dimension
            elif item_type == "dimension":
                dim_obj = item["object"]
                if dim_obj in self.dimensions:
                    self.dimensions.remove(dim_obj)

            # Dimension chain
            elif item_type in ("dimension_chain", "dimension_chain_handle"):
                chain_obj = item["object"]
                if isinstance(chain_obj, tuple):
                    chain_obj = chain_obj[0]
                if chain_obj in getattr(self, 'dimension_chains', []):
                    self.dimension_chains.remove(chain_obj)

            # Leader callout
            elif item_type in ("leader_callout", "leader_handle"):
                lead_obj = item["object"]
                if isinstance(lead_obj, tuple):
                    lead_obj = lead_obj[0]
                if lead_obj in getattr(self, 'leader_callouts', []):
                    self.leader_callouts.remove(lead_obj)

            # Circle
            elif item_type == "circle":
                circle_obj = item["object"]
                if circle_obj in self.circles:
                    self.circles.remove(circle_obj)

            # Arc
            elif item_type == "arc":
                arc_obj = item["object"]
                if arc_obj in self.arcs:
                        self.arcs.remove(arc_obj)
            elif item_type == "roof":
                target_roof = item["object"]
                if hasattr(self, 'delete_roof'): # Prefer specialized delete if available
                    self.delete_roof(target_roof)
                elif target_roof in getattr(self, 'roofs', []): # Fallback to direct list removal
                     self.roofs.remove(target_roof)

            elif item_type == "roof_line":
                rline = item["object"]
                roof = item.get("roof")
                if not roof:
                    for r in getattr(self, "roofs", []):
                        if (rline in getattr(r, "manual_lines", [])) or (rline in getattr(r, "solved_lines", [])):
                            roof = r
                            break
                if roof:
                    if hasattr(roof, "manual_lines") and rline in roof.manual_lines:
                        roof.manual_lines.remove(rline)
                    if hasattr(roof, "solved_lines") and rline in roof.solved_lines:
                        roof.solved_lines.remove(rline)
                    if hasattr(self, "solve_active_roof"):
                        self.solve_active_roof(roof)

            elif item_type == "stair":
                target_stair = item["object"]
                if target_stair in getattr(self, 'stairs', []):
                    self.stairs.remove(target_stair)

            elif item_type == "fixture":
                target_fix = item["object"]
                if target_fix in getattr(self, "fixtures", []):
                    self.fixtures.remove(target_fix)

            elif item_type == "column":
                target_col = item["object"]
                if target_col in getattr(self, "columns", []):
                    self.columns.remove(target_col)

            elif item_type == "beam":
                target_beam = item["object"]
                if target_beam in getattr(self, "beams", []):
                    self.beams.remove(target_beam)

            elif item_type == "railing":
                target_rail = item["object"]
                if target_rail in getattr(self, "railings", []):
                    self.railings.remove(target_rail)


        # Process room vertex deletions
        for room_id, indices in room_vertices_to_delete.items():
            # Find the actual room object in self.rooms
            target_room = next(
                (r for r in self.rooms if r.identifier == room_id), None)
            if not target_room:
                continue

            # Sort indices in descending order so earlier indices remain valid
            indices.sort(reverse=True)

            # Delete all requested vertices
            for idx in indices:
                if 0 <= idx < len(target_room.points):
                    del target_room.points[idx]

            # After all deletions, check if room still has enough points
            # Rooms now store only unique vertices (no closing point)
            # Need at least 3 points for a valid polygon
            if len(target_room.points) < 3:
                if target_room in self.rooms:
                    self.rooms.remove(target_room)

        for opening_id, indices in opening_vertices_to_delete.items():
            target_opening = next(
                (o for o in getattr(self, "floor_openings", []) if o.identifier == opening_id),
                None,
            )
            if not target_opening:
                continue
            for idx in sorted(set(indices), reverse=True):
                if 0 <= idx < len(target_opening.points):
                    del target_opening.points[idx]
            if len(target_opening.points) < 3 and target_opening in self.floor_openings:
                self.floor_openings.remove(target_opening)

        from ..geometry.room_holes import sync_stair_holes
        sync_stair_holes(self)

        from ..geometry.columns import prune_column_constraints
        prune_column_constraints(self)

        from ..geometry.constraints import prune_parametric_constraints
        prune_parametric_constraints(self)

        if hasattr(self, "prune_groups"):
            self.prune_groups()

        self.selected_items = kept_items
        self.queue_draw()

        self.emit('selection-changed', self.selected_items)
        self.emit('content-changed')

    def select_all(self):
        """Select all objects on the canvas"""
        self.selected_items.clear()

        # Select all walls
        for wall_set in self.wall_sets:
            for wall in wall_set:
                if not self.is_object_on_locked_layer(
                        wall) and self.is_object_on_visible_layer(wall):
                    self.selected_items.append(
                        {"type": "wall", "object": wall})

        # Select all room vertices
        for room in self.rooms:
            if not self.is_object_on_locked_layer(
                    room) and self.is_object_on_visible_layer(room):
                for idx in range(len(room.points)):
                    self.selected_items.append(
                        {"type": "vertex", "object": (room, idx)})

        # Select all doors
        for door_item in self.doors:
            # door_item is (wall, door, ratio)
            # check the door object (index 1) and parent wall (index 0)
            if not self.is_object_on_locked_layer(
                    door_item[1]) and self.is_object_on_visible_layer(
                    door_item[1]) and (door_item[0] is None or self.is_object_on_visible_layer(door_item[0])):
                self.selected_items.append(
                    {"type": "door", "object": door_item})

        # Select all windows
        for window_item in self.windows:
            if not self.is_object_on_locked_layer(
                    window_item[1]) and self.is_object_on_visible_layer(
                    window_item[1]) and (window_item[0] is None or self.is_object_on_visible_layer(window_item[0])):
                self.selected_items.append(
                    {"type": "window", "object": window_item})

        # Select all text objects
        for text in self.texts:
            if not self.is_object_on_locked_layer(
                    text) and self.is_object_on_visible_layer(text):
                self.selected_items.append({"type": "text", "object": text})

        # Select all dimensions
        for dim in self.dimensions:
            if not self.is_object_on_locked_layer(
                    dim) and self.is_object_on_visible_layer(dim):
                self.selected_items.append(
                    {"type": "dimension", "object": dim})

        # Select all dimension chains
        for chain in getattr(self, 'dimension_chains', []):
            if not self.is_object_on_locked_layer(
                    chain) and self.is_object_on_visible_layer(chain):
                self.selected_items.append(
                    {"type": "dimension_chain", "object": chain})

        # Select all leader callouts
        for callout in getattr(self, 'leader_callouts', []):
            if not self.is_object_on_locked_layer(
                    callout) and self.is_object_on_visible_layer(callout):
                self.selected_items.append(
                    {"type": "leader_callout", "object": callout})

        # Select all polylines
        for polyline_set in self.polyline_sets:
            for polyline in polyline_set:
                if not self.is_object_on_locked_layer(
                        polyline) and self.is_object_on_visible_layer(polyline):
                    self.selected_items.append(
                        {"type": "polyline", "object": polyline})

        # Select all circles
        for circle in self.circles:
            if not self.is_object_on_locked_layer(circle) and self.is_object_on_visible_layer(circle):
                self.selected_items.append({"type": "circle", "object": circle})

        # Select all arcs
        for arc in self.arcs:
            if not self.is_object_on_locked_layer(arc) and self.is_object_on_visible_layer(arc):
                self.selected_items.append({"type": "arc", "object": arc})

        # Select all roofs
        for roof in getattr(self, 'roofs', []):
            if not self.is_object_on_locked_layer(roof) and self.is_object_on_visible_layer(roof):
                self.selected_items.append({"type": "roof", "object": roof})

        # Select all stairs
        for stair in getattr(self, 'stairs', []):
            if not self.is_object_on_locked_layer(stair) and self.is_object_on_visible_layer(stair):
                self.selected_items.append({"type": "stair", "object": stair})

        # Select all manual floor openings
        for opening in getattr(self, 'floor_openings', []):
            if not self.is_object_on_locked_layer(opening) and self.is_object_on_visible_layer(opening):
                self.selected_items.append({"type": "floor_opening", "object": opening})

        # Select all fixtures & cabinetry
        for fix in getattr(self, 'fixtures', []):
            if not self.is_object_on_locked_layer(fix) and self.is_object_on_visible_layer(fix):
                self.selected_items.append({"type": "fixture", "object": fix})

        # Select all columns / posts
        for col in getattr(self, 'columns', []):
            if not self.is_object_on_locked_layer(col) and self.is_object_on_visible_layer(col):
                self.selected_items.append({"type": "column", "object": col})

        # Select all beams
        for beam in getattr(self, 'beams', []):
            if not self.is_object_on_locked_layer(beam) and self.is_object_on_visible_layer(beam):
                self.selected_items.append({"type": "beam", "object": beam})

        # Select all railings
        for rail in getattr(self, 'railings', []):
            if not self.is_object_on_locked_layer(rail) and self.is_object_on_visible_layer(rail):
                self.selected_items.append({"type": "railing", "object": rail})

        self.queue_draw()

        self.emit('selection-changed', self.selected_items)
        print(f"Selected {len(self.selected_items)} objects")

    def deselect_items_on_layer(self, layer_id):
        """Deselect all items belonging to the specified layer_id."""
        if not layer_id or not self.selected_items:
            return

        new_selection = []
        changed = False

        for item in self.selected_items:
            obj = item["object"]

            # Extract real object to check layer_id
            real_obj = obj
            otype = item.get("type")

            if otype in ("door", "window"):
                if isinstance(obj, tuple) and len(obj) >= 2:
                    real_obj = obj[1]
            elif otype == "vertex":
                if isinstance(obj, tuple) and len(obj) >= 1:
                    real_obj = obj[0]  # The room
            elif otype in ("wall_handle", "polyline_handle", "dimension_handle"):
                if isinstance(obj, tuple) and len(obj) >= 1:
                    real_obj = obj[0]

            # Check layer
            obj_layer = getattr(real_obj, 'layer_id', '')
            if obj_layer == layer_id:
                changed = True
            else:
                new_selection.append(item)

        if changed:
            self.selected_items = new_selection
            self.queue_draw()

            self.emit('selection-changed', self.selected_items)

    def deselect_non_visible_items(self):
        """Deselect any items in selected_items that are not on a currently visible/active-level layer."""
        if not self.selected_items:
            return

        new_selection = []
        changed = False

        for item in self.selected_items:
            obj = item["object"]
            real_obj = obj
            otype = item.get("type")

            if otype in ("door", "window"):
                if isinstance(obj, tuple) and len(obj) >= 2:
                    real_obj = obj[1]
            elif otype == "vertex":
                if isinstance(obj, tuple) and len(obj) >= 1:
                    real_obj = obj[0]
            elif otype in ("wall_handle", "polyline_handle", "dimension_handle", "arc_handle", "roof_line_handle"):
                if isinstance(obj, tuple) and len(obj) >= 1:
                    real_obj = obj[0]
            elif otype == "roof_line" and item.get("roof") is not None:
                real_obj = item.get("roof")

            if not self.is_object_on_visible_layer(real_obj) or self.is_object_on_locked_layer(real_obj):
                changed = True
            else:
                new_selection.append(item)

        if changed:
            self.selected_items = new_selection
            self.queue_draw()

            self.emit('selection-changed', self.selected_items)

    def copy_selected(self):
        """Copy selected items to clipboard"""
        import copy as copy_module
        self.clipboard.clear()
        memo = {}

        for item in self.selected_items:
            # Store a deep copy of the item dictionary using a shared memo so
            # shared references (e.g. a wall with doors/windows or a room with vertices)
            # remain consistent within the clipboard snapshot.
            self.clipboard.append(copy_module.deepcopy(item, memo))

    def cut_selected(self):
        """Cut selected items (copy + delete)"""
        self.copy_selected()
        self.delete_selected()
        self.save_state()

    def _resolve_live_wall(self, wall_ref):
        """Find the live Wall instance in self.wall_sets matching wall_ref."""
        if wall_ref is None:
            return None
        wid = getattr(wall_ref, "identifier", None)
        for wall_set in self.wall_sets:
            for w in wall_set:
                if w is wall_ref or (wid and getattr(w, "identifier", None) == wid):
                    return w
        return wall_ref

    def _next_opening_ratio(self, wall, base_ratio: float, is_window: bool = True) -> float:
        """Compute a non-overlapping ratio along `wall` for a pasted door or window."""
        existing_ratios = []
        collection = self.windows if is_window else self.doors
        wid = getattr(wall, "identifier", None)
        for w, _, r in collection:
            if w is wall or (wid and getattr(w, "identifier", None) == wid):
                existing_ratios.append(r)

        candidate = base_ratio + 0.1
        step = 0.1
        attempts = 0
        while attempts < 9:
            if 0.05 <= candidate <= 0.95 and all(abs(candidate - r) > 0.04 for r in existing_ratios):
                return candidate
            candidate += step
            if candidate > 0.95:
                candidate = max(0.05, base_ratio - step)
                step += 0.1
            attempts += 1
        return max(0.05, min(0.95, base_ratio + 0.05))

    def paste(self):
        """Paste clipboard items with offset"""
        if not self.clipboard:
            return

        import copy as copy_module

        # Offset for pasted items (12 inches down and right)
        offset = (12, 12)

        # Clear current selection
        self.selected_items.clear()

        # Pass 1: Paste walls first so doors/windows copied with their wall can attach to the new wall
        pasted_wall_map = {}
        for item in self.clipboard:
            if item.get("type") == "wall":
                wall = item["object"]
                old_wid = getattr(wall, "identifier", None)
                wall_id = self.generate_identifier(
                    "wall", self.existing_ids
                )
                self.existing_ids.append(wall_id)
                # Create new wall with offset
                new_wall = self.Wall(
                    start=(
                        wall.start[0] + offset[0],
                        wall.start[1] + offset[1]),
                    end=(
                        wall.end[0] + offset[0],
                        wall.end[1] + offset[1]),
                    width=wall.width,
                    height=wall.height,
                    exterior_wall=wall.exterior_wall,
                    identifier=wall_id,
                    layer_id=self.active_layer_id,
                    height_at_end=getattr(wall, "height_at_end", wall.height))
                # Copy all other properties (restrict footers to ground floor)
                allow_footer = is_layer_on_ground_floor(
                    self.active_layer_id, self.layers, self.levels
                )
                new_wall.footer = bool(wall.footer and allow_footer)
                new_wall.footer_left_offset = wall.footer_left_offset
                new_wall.footer_right_offset = wall.footer_right_offset
                new_wall.footer_depth = wall.footer_depth
                new_wall.symbolic = bool(
                    getattr(wall, "symbolic", False) and allow_footer
                )
                new_wall.material = wall.material
                new_wall.interior_finish = wall.interior_finish
                new_wall.exterior_finish = wall.exterior_finish
                new_wall.stud_spacing = wall.stud_spacing
                new_wall.insulation_type = wall.insulation_type
                new_wall.fire_rating = wall.fire_rating
                new_wall.is_curved = getattr(wall, "is_curved", False)
                if new_wall.is_curved and getattr(wall, "arc_center", None):
                    new_wall.arc_center = (
                        wall.arc_center[0] + offset[0],
                        wall.arc_center[1] + offset[1],
                    )
                    new_wall.arc_radius = getattr(wall, "arc_radius", None)

                if old_wid:
                    pasted_wall_map[old_wid] = new_wall
                pasted_wall_map[id(wall)] = new_wall

                # Add to a new wall set
                self.wall_sets.append([new_wall])
                self.selected_items.append(
                    {"type": "wall", "object": new_wall})

        # Pass 2: Paste all other non-wall items
        for item in self.clipboard:
            item_type = item.get("type")

            if item_type == "wall":
                continue

            elif item_type == "door":
                # Doors are (wall, door, ratio) tuples
                old_wall, door, ratio = item["object"]
                new_door = copy_module.deepcopy(door)
                new_door.identifier = self.generate_identifier(
                    "door", self.existing_ids)
                new_door.layer_id = self.active_layer_id
                self.existing_ids.append(new_door.identifier)

                old_wid = getattr(old_wall, "identifier", None)
                if old_wid and old_wid in pasted_wall_map:
                    target_wall = pasted_wall_map[old_wid]
                    new_ratio = ratio
                elif id(old_wall) in pasted_wall_map:
                    target_wall = pasted_wall_map[id(old_wall)]
                    new_ratio = ratio
                else:
                    target_wall = self._resolve_live_wall(old_wall)
                    new_ratio = self._next_opening_ratio(target_wall, ratio, is_window=False)

                new_door_tuple = (target_wall, new_door, new_ratio)
                self.doors.append(new_door_tuple)
                self.selected_items.append(
                    {"type": "door", "object": new_door_tuple})

            elif item_type == "window":
                # Windows are (wall, window, ratio) tuples
                old_wall, window, ratio = item["object"]
                new_window = copy_module.deepcopy(window)
                new_window.identifier = self.generate_identifier(
                    "window", self.existing_ids)
                new_window.layer_id = self.active_layer_id
                self.existing_ids.append(new_window.identifier)

                old_wid = getattr(old_wall, "identifier", None)
                if old_wid and old_wid in pasted_wall_map:
                    target_wall = pasted_wall_map[old_wid]
                    new_ratio = ratio
                elif id(old_wall) in pasted_wall_map:
                    target_wall = pasted_wall_map[id(old_wall)]
                    new_ratio = ratio
                else:
                    target_wall = self._resolve_live_wall(old_wall)
                    new_ratio = self._next_opening_ratio(target_wall, ratio, is_window=True)

                new_window_tuple = (target_wall, new_window, new_ratio)
                self.windows.append(new_window_tuple)
                self.selected_items.append(
                    {"type": "window", "object": new_window_tuple})

            elif item_type == "text":
                text = item["object"]
                # Create new text with offset
                new_text = copy_module.deepcopy(text)
                new_text.x = text.x + offset[0]
                new_text.y = text.y + offset[1]
                new_text.identifier = self.generate_identifier(
                    "text", self.existing_ids)
                self.existing_ids.append(new_text.identifier)

                self.texts.append(new_text)
                self.selected_items.append(
                    {"type": "text", "object": new_text})

            elif item_type == "dimension":
                dim = item["object"]
                dim_id = self.generate_identifier(
                    "dimension", self.existing_ids
                )
                self.existing_ids.append(dim_id)
                # Create new dimension with offset
                new_dim = self.Dimension(
                    start=(
                        dim.start[0] + offset[0],
                        dim.start[1] + offset[1]),
                    end=(
                        dim.end[0] + offset[0],
                        dim.end[1] + offset[1]),
                    offset=dim.offset,
                    identifier=dim_id,
                    text_size=dim.text_size,
                    show_arrows=dim.show_arrows,
                    line_style=dim.line_style,
                    color=dim.color)

                self.dimensions.append(new_dim)
                self.selected_items.append(
                    {"type": "dimension", "object": new_dim})

            elif item_type == "dimension_chain":
                chain = item["object"]
                new_points = [
                    (p[0] + offset[0], p[1] + offset[1]) for p in chain.points
                ]
                new_chain = copy_module.deepcopy(chain)
                new_chain.points = new_points
                new_chain.identifier = self.generate_identifier(
                    "dim_chain", self.existing_ids)
                self.existing_ids.append(new_chain.identifier)
                self.dimension_chains.append(new_chain)
                self.selected_items.append(
                    {"type": "dimension_chain", "object": new_chain})

            elif item_type == "leader_callout":
                lead = item["object"]
                new_lead = copy_module.deepcopy(lead)
                new_lead.tip = (
                    lead.tip[0] + offset[0], lead.tip[1] + offset[1]
                )
                new_lead.elbow = (
                    lead.elbow[0] + offset[0], lead.elbow[1] + offset[1]
                )
                new_lead.shoulder = (
                    lead.shoulder[0] + offset[0], lead.shoulder[1] + offset[1]
                )
                new_lead.identifier = self.generate_identifier(
                    "leader", self.existing_ids)
                self.existing_ids.append(new_lead.identifier)
                self.leader_callouts.append(new_lead)
                self.selected_items.append(
                    {"type": "leader_callout", "object": new_lead})

            elif item_type == "fixture":
                fix = item["object"]
                new_fix = copy_module.deepcopy(fix)
                new_fix.x = fix.x + offset[0]
                new_fix.y = fix.y + offset[1]
                new_fix.identifier = self.generate_identifier(
                    "fixture", self.existing_ids)
                new_fix.layer_id = self.active_layer_id
                self.existing_ids.append(new_fix.identifier)
                if not hasattr(self, "fixtures"):
                    self.fixtures = []
                self.fixtures.append(new_fix)
                self.selected_items.append(
                    {"type": "fixture", "object": new_fix})

            elif item_type == "column":
                col = item["object"]
                new_col = copy_module.deepcopy(col)
                new_col.x = col.x + offset[0]
                new_col.y = col.y + offset[1]
                new_col.identifier = self.generate_identifier(
                    "column", self.existing_ids)
                new_col.layer_id = self.active_layer_id
                self.existing_ids.append(new_col.identifier)
                if not hasattr(self, "columns"):
                    self.columns = []
                self.columns.append(new_col)
                self.selected_items.append(
                    {"type": "column", "object": new_col})

            elif item_type == "beam":
                beam = item["object"]
                new_beam = copy_module.deepcopy(beam)
                new_beam.start = (
                    beam.start[0] + offset[0],
                    beam.start[1] + offset[1],
                )
                new_beam.end = (
                    beam.end[0] + offset[0],
                    beam.end[1] + offset[1],
                )
                new_beam.identifier = self.generate_identifier(
                    "beam", self.existing_ids)
                new_beam.layer_id = self.active_layer_id
                self.existing_ids.append(new_beam.identifier)
                if not hasattr(self, "beams"):
                    self.beams = []
                self.beams.append(new_beam)
                self.selected_items.append(
                    {"type": "beam", "object": new_beam})

            elif item_type == "railing":
                rail = item["object"]
                new_rail = copy_module.deepcopy(rail)
                new_rail.start = (
                    rail.start[0] + offset[0],
                    rail.start[1] + offset[1],
                )
                new_rail.end = (
                    rail.end[0] + offset[0],
                    rail.end[1] + offset[1],
                )
                new_rail.identifier = self.generate_identifier(
                    "railing", self.existing_ids)
                new_rail.layer_id = self.active_layer_id
                self.existing_ids.append(new_rail.identifier)
                if not hasattr(self, "railings"):
                    self.railings = []
                self.railings.append(new_rail)
                self.selected_items.append(
                    {"type": "railing", "object": new_rail})

            elif item_type == "polyline":
                poly = item["object"]
                # Create new polyline with offset
                new_poly = copy_module.deepcopy(poly)
                new_poly.start = (
                    poly.start[0] + offset[0],
                    poly.start[1] + offset[1])
                new_poly.end = (
                    poly.end[0] + offset[0],
                    poly.end[1] + offset[1])
                new_poly.identifier = self.generate_identifier(
                    "polyline", self.existing_ids)
                self.existing_ids.append(new_poly.identifier)

                # Add as a new polyline set
                self.polyline_sets.append([new_poly])
                self.selected_items.append(
                    {
                        "type": "polyline",
                        "object": new_poly,
                        "identifier": new_poly.identifier,
                    })

            elif item_type == "circle":
                circle = item["object"]
                new_circle = copy_module.deepcopy(circle)
                new_circle.center = (
                    circle.center[0] + offset[0],
                    circle.center[1] + offset[1])
                new_circle.identifier = self.generate_identifier(
                    "circle", self.existing_ids)
                self.existing_ids.append(new_circle.identifier)
                self.circles.append(new_circle)
                self.selected_items.append(
                    {"type": "circle", "object": new_circle})

            elif item_type == "arc":
                arc = item["object"]
                new_arc = copy_module.deepcopy(arc)
                new_arc.center = (
                    arc.center[0] + offset[0],
                    arc.center[1] + offset[1])
                new_arc.identifier = self.generate_identifier(
                    "arc", self.existing_ids)
                self.existing_ids.append(new_arc.identifier)
                self.arcs.append(new_arc)
                self.selected_items.append(
                    {"type": "arc", "object": new_arc})

            elif item_type == "stair":
                stair = item["object"]
                new_stair = copy_module.deepcopy(stair)
                new_stair.start_point = (
                    stair.start_point[0] + offset[0],
                    stair.start_point[1] + offset[1])
                new_stair.identifier = self.generate_identifier(
                    "stair", self.existing_ids)
                new_stair.layer_id = self.active_layer_id
                self.existing_ids.append(new_stair.identifier)
                self.stairs.append(new_stair)
                self.selected_items.append(
                    {"type": "stair", "object": new_stair})

            elif item_type == "roof":
                roof = item["object"]
                new_roof = copy_module.deepcopy(roof)
                new_roof.identifier = self.generate_identifier(
                    "roof", self.existing_ids)
                new_roof.layer_id = self.active_layer_id
                self.existing_ids.append(new_roof.identifier)
                new_roof.outline_points = [
                    (pt[0] + offset[0], pt[1] + offset[1])
                    for pt in getattr(roof, "outline_points", [])
                ]
                if getattr(roof, "footprint_points", None):
                    new_roof.footprint_points = [
                        (pt[0] + offset[0], pt[1] + offset[1])
                        for pt in roof.footprint_points
                    ]
                for attr in (
                    "ridge_lines", "hip_lines", "valley_lines",
                    "rake_lines", "eave_lines", "tie_in_lines",
                ):
                    segs = getattr(roof, attr, [])
                    setattr(new_roof, attr, [
                        ((s[0] + offset[0], s[1] + offset[1]), (e[0] + offset[0], e[1] + offset[1]))
                        for s, e in segs
                    ])
                for line_list_attr in ("manual_lines", "solved_lines"):
                    for rl in getattr(new_roof, line_list_attr, []):
                        rl.start = (rl.start[0] + offset[0], rl.start[1] + offset[1])
                        rl.end = (rl.end[0] + offset[0], rl.end[1] + offset[1])
                self.roofs.append(new_roof)
                self.selected_items.append(
                    {"type": "roof", "object": new_roof})

            elif item_type == "vertex":
                # Room vertices - we'll handle this by pasting the whole room
                # Skip individual vertices
                pass

        # Handle rooms (check for room objects in clipboard)
        rooms_to_paste = set()
        for item in self.clipboard:
            if item["type"] == "vertex":
                room, idx = item["object"]
                key = getattr(room, "identifier", None) or id(room)
                rooms_to_paste.add(key)
            elif item["type"] == "room":
                room = item["object"]
                key = getattr(room, "identifier", None) or id(room)
                rooms_to_paste.add(key)

        # Paste unique rooms
        for item in self.clipboard:
            if item["type"] in ("vertex", "room"):
                room = (
                    item["object"][0]
                    if item["type"] == "vertex"
                    else item["object"]
                )
                key = getattr(room, "identifier", None) or id(room)
                if key in rooms_to_paste:
                    room_id = self.generate_identifier(
                        "room", self.existing_ids
                    )
                    self.existing_ids.append(room_id)
                    # Create new room with offset
                    new_points = [(pt[0] + offset[0], pt[1] + offset[1])
                                  for pt in room.points]
                    new_room = self.Room(
                        points=new_points,
                        height=room.height,
                        identifier=room_id,
                        layer_id=self.active_layer_id)
                    new_room.floor_type = room.floor_type
                    new_room.wall_finish = room.wall_finish
                    new_room.room_type = room.room_type
                    new_room.name = room.name
                    new_room.slab = getattr(room, "slab", False)
                    new_room.slab_thickness = getattr(room, "slab_thickness", 4.0)
                    new_room.slab_reinforcement = getattr(room, "slab_reinforcement", "none")
                    new_room.slab_edge_type = getattr(room, "slab_edge_type", "monolithic")

                    self.rooms.append(new_room)
                    # Add all vertices to selection
                    for i in range(len(new_room.points)):
                        self.selected_items.append(
                            {"type": "vertex", "object": (new_room, i)})

                    rooms_to_paste.remove(key)  # Don't paste again

        self.save_state()
        self.queue_draw()

        self.emit('content-changed')
        self.emit('selection-changed', self.selected_items)

    def add_parametric_constraint_for_selection(self, rule_type: str) -> object | None:
        """Create and solve a parametric constraint linking the current selection."""
        from ..geometry.constraints import (
            create_parametric_constraint,
            selected_constrainable_ids,
        )

        target_ids = selected_constrainable_ids(getattr(self, "selected_items", ()))
        try:
            constraint = create_parametric_constraint(self, rule_type, target_ids)
        except ValueError:
            return None
        self.save_state()
        self.queue_draw()
        self.emit("content-changed")
        return constraint

    def solve_all_parametric_constraints(self) -> int:
        """Re-solve every enabled parametric constraint on the canvas."""
        from ..geometry.constraints import solve_parametric_constraints

        changed = solve_parametric_constraints(self)
        if changed > 0:
            self.save_state()
            self.queue_draw()
            self.emit("content-changed")
        return changed


def create_canvas_area(config_constants):
    return CanvasArea(config_constants)
