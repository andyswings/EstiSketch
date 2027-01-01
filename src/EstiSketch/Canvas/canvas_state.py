import copy
from typing import Any


class CanvasStateMixin:
    undo_stack: list[Any]
    redo_stack: list[Any]

    def _rebind_opening_walls(self) -> None:
        """Ensure every door/window tuple references the live Wall instance in ``wall_sets``."""
        live_by_id: dict[int, object] = {}
        live_by_identifier: dict[str, object] = {}
        for wall_set in getattr(self, "wall_sets", []) or []:
            for wall in wall_set or []:
                live_by_id[id(wall)] = wall
                wid = getattr(wall, "identifier", "")
                if wid:
                    live_by_identifier[str(wid)] = wall

        for attr in ("doors", "windows"):
            items = getattr(self, attr, None)
            if not items:
                continue
            rebound: list[tuple[object, object, float]] = []
            for entry in items:
                if not isinstance(entry, tuple) or len(entry) < 3:
                    continue
                attached_wall, opening, ratio = entry[0], entry[1], entry[2]
                if attached_wall is not None and id(attached_wall) not in live_by_id:
                    wid = str(getattr(attached_wall, "identifier", "") or "")
                    if wid and wid in live_by_identifier:
                        attached_wall = live_by_identifier[wid]
                rebound.append((attached_wall, opening, ratio))
            setattr(self, attr, rebound)

    def save_state(self):
        from ..geometry.annotations import sync_associative_dimensions

        sync_associative_dimensions(self)
        # Deep-copy the entire snapshot dict in one call so doors, windows,
        # wall_sets, and walls share a single memo dict and preserve identity.
        raw_state = {
            "wall_sets": self.wall_sets,
            "walls": self.walls,
            "current_wall": self.current_wall,
            "drawing_wall": self.drawing_wall,
            "rooms": self.rooms,
            "current_room_points": self.current_room_points,
            "floor_openings": getattr(self, "floor_openings", []),
            "current_opening_points": getattr(self, "current_opening_points", []),
            "fixtures": getattr(self, "fixtures", []),
            "columns": getattr(self, "columns", []),
            "column_constraints": getattr(self, "column_constraints", []),
            "parametric_constraints": getattr(self, "parametric_constraints", []),
            "beams": getattr(self, "beams", []),
            "railings": getattr(self, "railings", []),
            "polylines": self.polylines,
            "polyline_sets": self.polyline_sets,
            "doors": self.doors,
            "windows": self.windows,
            "texts": self.texts,
            "dimensions": self.dimensions,
            "circles": self.circles,
            "arcs": self.arcs,
            "roofs": getattr(self, "roofs", []),
            "stairs": getattr(self, "stairs", []),
            "blueprints": getattr(self, "blueprints", []),
            "dimension_chains": getattr(self, "dimension_chains", []),
            "leader_callouts": getattr(self, "leader_callouts", []),
            "groups": getattr(self, "groups", []),
            "building_units": getattr(self, "building_units", []),
            "custom_assets": getattr(self, "custom_assets", []),
            "overrides_3d": getattr(self, "overrides_3d", {}),
            "north_angle": float(getattr(self, "north_angle", 0.0)),
        }
        state = copy.deepcopy(raw_state)
        self.undo_stack.append(state)
        if getattr(self.config, "ENABLE_UNDO_REDO_LIMIT", True):
            limit = max(1, int(getattr(self.config, "UNDO_REDO_LIMIT", 50) or 50))
            while len(self.undo_stack) > limit:
                self.undo_stack.pop(0)
        import traceback
        stack = traceback.extract_stack()
        caller = stack[-2]
        print(f"save_state called from {caller.filename}:{caller.lineno} in {caller.name}")
        print(
            f"save_state: {len(self.wall_sets)} wall sets, {len(self.walls)} walls, "
            f"{len(self.rooms)} rooms, {len(getattr(self, 'roofs', []))} roofs"
        )

    def restore_state(self, state):
        restored = copy.deepcopy(state)
        self.wall_sets = restored["wall_sets"]
        self.walls = restored["walls"]
        self.current_wall = restored["current_wall"]
        self.drawing_wall = restored["drawing_wall"]
        self.rooms = restored["rooms"]
        self.current_room_points = restored["current_room_points"]
        self.floor_openings = restored.get("floor_openings", [])
        self.current_opening_points = restored.get("current_opening_points", [])
        self.current_opening_preview = None
        self.fixtures = restored.get("fixtures", [])
        self.columns = restored.get("columns", [])
        self.column_constraints = restored.get("column_constraints", [])
        self.parametric_constraints = restored.get("parametric_constraints", [])
        self.beams = restored.get("beams", [])
        if hasattr(self, "_reset_beam_interaction_state"):
            self._reset_beam_interaction_state()
        self.railings = restored.get("railings", [])
        if hasattr(self, "_reset_railing_interaction_state"):
            self._reset_railing_interaction_state()
        self.polylines = restored.get("polylines", [])
        self.polyline_sets = restored.get("polyline_sets", [])
        self.doors = restored.get("doors", [])
        self.windows = restored.get("windows", [])
        self.texts = restored.get("texts", [])
        self.dimensions = restored.get("dimensions", [])
        self.circles = restored.get("circles", [])
        self.arcs = restored.get("arcs", [])
        self.roofs = restored.get("roofs", [])
        self.current_roof_polygon_points = []
        self.current_roof_polygon_preview = None
        self.roof_polygon_rect_start = None
        self.dragging_roof_vertex = None
        self.stairs = restored.get("stairs", [])
        self.blueprints = restored.get("blueprints", [])
        self.dimension_chains = restored.get("dimension_chains", [])
        self.leader_callouts = restored.get("leader_callouts", [])
        self.groups = restored.get("groups", [])
        self.building_units = restored.get("building_units", [])
        self.custom_assets = restored.get("custom_assets", [])
        self.overrides_3d = restored.get("overrides_3d", {})
        self.north_angle = float(restored.get("north_angle", 0.0))
        self._rebind_opening_walls()
        from ..geometry.room_holes import sync_stair_holes
        sync_stair_holes(self)
        self.snap_type = "none"
        self.queue_draw()
        if hasattr(self, "emit"):
            self.emit('content-changed')
        print(
            f"restore_state: {len(self.wall_sets)} wall sets, {len(self.walls)} walls, {len(self.rooms)} rooms")

    def undo(self):
        # We need at least 2 states: current state (to save) and previous state
        # (to restore)
        if len(self.undo_stack) < 2:
            print("Nothing to undo.")
            return

        # 1. Pop the current state (which represents the canvas NOW)
        current_state = self.undo_stack.pop()

        # 2. Move it to the redo stack so we can go back
        self.redo_stack.append(current_state)

        # 3. Peek at the *new* top of the undo stack (the PREVIOUS state)
        previous_state = self.undo_stack[-1]

        # 4. Restore that previous state
        self.restore_state(previous_state)

    def redo(self):
        if not self.redo_stack:
            print("Nothing to redo.")
            return

        # 1. Pop the next state from the redo stack
        next_state = self.redo_stack.pop()

        # 2. Push it back onto the undo stack (it becomes the current state)
        self.undo_stack.append(next_state)

        # 3. Restore it
        self.restore_state(next_state)
